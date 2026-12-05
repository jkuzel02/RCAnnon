"""FastAPI ASGI application and optional local-only FastMCP server."""

from contextlib import AsyncExitStack, asynccontextmanager
import hmac
import ipaddress
import logging
import time
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
import httpx
from starlette.routing import Route
from pydantic import BaseModel, ConfigDict

from rcannon.config import Settings
from rcannon.contracts import NonBlankText, RCAReport, TimeWindow, Workflow
from rcannon.service import (
    ConfigurationError,
    InvalidInputError,
    NamespaceDeniedError,
    RCAnnonService,
    UpstreamError,
)


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
logger = logging.getLogger(__name__)


def _has_active_handler(target: logging.Logger) -> bool:
    current: logging.Logger | None = target
    while current is not None:
        if any(
            not isinstance(handler, logging.NullHandler)
            for handler in current.handlers
        ):
            return True
        if not current.propagate:
            break
        current = current.parent
    return False


def _configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Ensure RCAnnon INFO logs appear under default ASGI servers."""
    pkg_logger = logging.getLogger("rcannon")
    if pkg_logger.level == logging.NOTSET:
        pkg_logger.setLevel(level)
    if not _has_active_handler(pkg_logger):
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(levelname)s %(name)s: %(message)s")
        )
        pkg_logger.addHandler(handler)
    return pkg_logger


def _duration_ms(started: float) -> float:
    return max(0.0, round((time.perf_counter() - started) * 1000.0, 1))


def _route_path(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else "unknown"


def _error_reason(exc: Exception) -> str:
    if isinstance(exc, InvalidInputError):
        return "invalid_input"
    if isinstance(exc, NamespaceDeniedError):
        return "namespace_denied"
    if isinstance(exc, ConfigurationError):
        return "configuration_error"
    if isinstance(exc, UpstreamError):
        return "upstream_error"
    return "unexpected_error"


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: NonBlankText
    incident: NonBlankText
    workflow: Workflow | None = None
    time_window: TimeWindow | None = None


class DefaultWorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: Workflow


class AnalyzeResponse(BaseModel):
    workflow: Workflow
    report: str | RCAReport


def _is_loopback_client(client: tuple[str, int] | None) -> bool:
    if not client or not isinstance(client[0], str):
        return False
    try:
        return ipaddress.ip_address(client[0]).is_loopback
    except ValueError:
        return False


def _is_local_host_header(host: str | None) -> bool:
    if not host:
        return False
    try:
        parsed = urlsplit(f"http://{host.strip()}")
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.hostname in _LOCAL_HOSTS
        and parsed.username is None
        and parsed.password is None
        and parsed.path == ""
        and parsed.query == ""
        and parsed.fragment == ""
    )


def _is_valid_local_origin(origin: str | None) -> bool:
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin.strip())
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme in ("http", "https")
        and parsed.hostname in _LOCAL_HOSTS
        and parsed.username is None
        and parsed.password is None
        and parsed.path == ""
        and parsed.query == ""
        and parsed.fragment == ""
    )


class _LocalMCPGuardMiddleware:
    """Reject non-loopback or rebinding-prone requests."""

    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(
        self, scope: dict[str, Any], receive: Any, send: Any
    ) -> None:
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope_type == "websocket":
            logger.warning("Local MCP websocket rejected code=1008")
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope_type != "http":
            return

        hosts: list[str] = []
        origins: list[str] = []
        for key, value in scope.get("headers", ()):
            name = key.decode("latin-1").lower()
            if name == "host":
                hosts.append(value.decode("latin-1"))
            elif name == "origin":
                origins.append(value.decode("latin-1"))

        rejection_reason: str | None = None
        if not _is_loopback_client(scope.get("client")):
            rejection_reason = "non_loopback_client"
        elif len(hosts) != 1 or not _is_local_host_header(hosts[0]):
            rejection_reason = "invalid_host"
        elif len(origins) > 1 or not _is_valid_local_origin(
            origins[0] if origins else None
        ):
            rejection_reason = "invalid_origin"

        if rejection_reason is not None:
            logger.warning(
                "Local MCP request rejected status=403 reason=%s",
                rejection_reason,
            )
            response = JSONResponse(
                status_code=403,
                content={"detail": "MCP access is restricted to localhost."},
            )
            await response(scope, receive, send)
            return

        await self._app(scope, receive, send)


def _build_mcp(service: RCAnnonService) -> FastMCP:
    mcp = FastMCP("rcannon", mask_error_details=True)

    @mcp.tool()
    async def analyze_incident(
        namespace: str,
        incident: str,
        workflow: str | None = None,
    ) -> dict[str, Any]:
        """Analyze a Kubernetes incident in an allowlisted namespace."""
        started = time.perf_counter()
        try:
            selected, report = await service.analyze(
                namespace=namespace,
                incident=incident,
                workflow=workflow,
            )
        except (
            InvalidInputError,
            NamespaceDeniedError,
            ConfigurationError,
            UpstreamError,
        ) as exc:
            level = (
                logging.ERROR
                if isinstance(exc, (ConfigurationError, UpstreamError))
                else logging.WARNING
            )
            logger.log(
                level,
                "MCP tool failed tool=analyze_incident reason=%s "
                "duration_ms=%.1f",
                _error_reason(exc),
                _duration_ms(started),
            )
            raise ToolError(str(exc)) from None
        except Exception as exc:
            logger.error(
                "MCP tool failed tool=analyze_incident "
                "reason=unexpected_error error_type=%s duration_ms=%.1f",
                type(exc).__name__,
                _duration_ms(started),
            )
            raise ToolError("Internal error.") from None
        logger.info(
            "MCP tool completed tool=analyze_incident workflow=%s "
            "duration_ms=%.1f",
            selected.value,
            _duration_ms(started),
        )
        serialized = (
            report.model_dump(mode="json")
            if isinstance(report, RCAReport)
            else report
        )
        return {"workflow": selected.value, "report": serialized}

    @mcp.tool()
    def list_workflows() -> dict[str, Any]:
        """List available RCA workflows and the current default."""
        default_workflow = service.get_default_workflow().value
        logger.info(
            "MCP tool completed tool=list_workflows default_workflow=%s",
            default_workflow,
        )
        return {
            "workflows": service.list_workflows(),
            "default": default_workflow,
        }

    @mcp.tool()
    async def collect_evidence(namespace: str) -> dict[str, Any]:
        """Collect redacted evidence for an allowlisted namespace."""
        started = time.perf_counter()
        try:
            snapshot = await service.collect_evidence(namespace)
        except (
            InvalidInputError,
            NamespaceDeniedError,
            ConfigurationError,
            UpstreamError,
        ) as exc:
            level = (
                logging.ERROR
                if isinstance(exc, (ConfigurationError, UpstreamError))
                else logging.WARNING
            )
            logger.log(
                level,
                "MCP tool failed tool=collect_evidence reason=%s "
                "duration_ms=%.1f",
                _error_reason(exc),
                _duration_ms(started),
            )
            raise ToolError(str(exc)) from None
        except Exception as exc:
            logger.error(
                "MCP tool failed tool=collect_evidence "
                "reason=unexpected_error error_type=%s duration_ms=%.1f",
                type(exc).__name__,
                _duration_ms(started),
            )
            raise ToolError("Internal error.") from None
        logger.info(
            "MCP tool completed tool=collect_evidence duration_ms=%.1f",
            _duration_ms(started),
        )
        return snapshot

    return mcp


class UnauthorizedError(Exception):
    """Raised when bearer authentication fails."""


def create_app(
    settings: Settings | None = None,
    *,
    service: RCAnnonService | None = None,
) -> FastAPI:
    """Create the RCAnnon ASGI application."""
    _configure_logging()
    resolved_settings = Settings.from_env() if settings is None else settings
    owns_service = service is None
    shared_service = (
        RCAnnonService(resolved_settings) if service is None else service
    )

    mcp_app: Any | None = None
    if resolved_settings.enable_local_mcp:
        mcp = _build_mcp(shared_service)
        mcp_app = mcp.http_app(path="/mcp", stateless_http=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncExitStack() as stack:
            if mcp_app is not None:
                await stack.enter_async_context(mcp_app.lifespan(app))
            try:
                logger.info(
                    "RCAnnon service started default_workflow=%s "
                    "local_mcp_enabled=%s allowed_namespaces=%d "
                    "kubeconfig_configured=%s",
                    shared_service.get_default_workflow().value,
                    resolved_settings.enable_local_mcp,
                    len(resolved_settings.allowed_namespaces),
                    resolved_settings.rca_kubeconfig_file is not None,
                )
                yield
            finally:
                if owns_service:
                    await shared_service.close()
                logger.info("RCAnnon service stopped")

    app = FastAPI(
        title="RCAnnon",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    def require_bearer_auth(
        authorization: Annotated[str | None, Header()] = None,
    ) -> None:
        expected = resolved_settings.rcannon_api_token
        if not expected:
            raise ConfigurationError("RCANNON_API_TOKEN is not configured.")
        if not authorization:
            raise UnauthorizedError("Unauthorized.")
        scheme, _, provided = authorization.partition(" ")
        if not scheme.isascii() or scheme.lower() != "bearer" or not provided:
            raise UnauthorizedError("Unauthorized.")
        try:
            provided_bytes = provided.encode("ascii")
            expected_bytes = expected.encode("ascii")
        except UnicodeEncodeError:
            raise UnauthorizedError("Unauthorized.") from None
        if not hmac.compare_digest(provided_bytes, expected_bytes):
            raise UnauthorizedError("Unauthorized.")

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning(
            "REST request failed path=%s status=422 reason=validation_failed",
            _route_path(request),
        )
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload."},
        )

    @app.exception_handler(InvalidInputError)
    async def handle_invalid_input(
        request: Request, exc: InvalidInputError
    ) -> JSONResponse:
        logger.warning(
            "REST request failed path=%s status=400 reason=invalid_input",
            _route_path(request),
        )
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(NamespaceDeniedError)
    async def handle_namespace_denied(
        request: Request, exc: NamespaceDeniedError
    ) -> JSONResponse:
        logger.warning(
            "REST request failed path=%s status=403 reason=namespace_denied",
            _route_path(request),
        )
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(UnauthorizedError)
    async def handle_unauthorized(
        request: Request, exc: UnauthorizedError
    ) -> JSONResponse:
        logger.warning(
            "REST request failed path=%s status=401 reason=unauthorized",
            _route_path(request),
        )
        return JSONResponse(
            status_code=401,
            content={"detail": "Unauthorized."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(ConfigurationError)
    async def handle_configuration_error(
        request: Request, exc: ConfigurationError
    ) -> JSONResponse:
        logger.error(
            "REST request failed path=%s status=503 "
            "reason=configuration_error",
            _route_path(request),
        )
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(UpstreamError)
    async def handle_upstream_error(
        request: Request, exc: UpstreamError
    ) -> JSONResponse:
        logger.error(
            "REST request failed path=%s status=502 reason=upstream_error",
            _route_path(request),
        )
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    auth_dep = [Depends(require_bearer_auth)]

    @app.get("/api/health", dependencies=auth_dep)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/workflows", dependencies=auth_dep)
    async def list_workflows() -> dict[str, Any]:
        return {
            "workflows": shared_service.list_workflows(),
            "default": shared_service.get_default_workflow().value,
        }

    @app.get("/api/workflows/default", dependencies=auth_dep)
    async def get_default_workflow() -> dict[str, str]:
        return {"workflow": shared_service.get_default_workflow().value}

    @app.put("/api/workflows/default", dependencies=auth_dep)
    async def set_default_workflow(
        body: DefaultWorkflowRequest,
    ) -> dict[str, str]:
        selected = shared_service.set_default_workflow(body.workflow)
        logger.info(
            "REST default workflow updated workflow=%s", selected.value
        )
        return {"workflow": selected.value}

    @app.post(
        "/api/analyze",
        dependencies=auth_dep,
        response_model=AnalyzeResponse,
    )
    async def analyze(body: AnalyzeRequest) -> AnalyzeResponse:
        started = time.perf_counter()
        selected, report = await shared_service.analyze(
            namespace=body.namespace,
            incident=body.incident,
            workflow=body.workflow,
            time_window=body.time_window,
        )
        logger.info(
            "REST analyze completed workflow=%s duration_ms=%.1f",
            selected.value,
            _duration_ms(started),
        )
        return AnalyzeResponse(workflow=selected, report=report)

    if mcp_app is not None:
        app.router.routes.append(
            Route(
                "/mcp",
                endpoint=_LocalMCPGuardMiddleware(mcp_app),
                methods=["GET", "POST", "DELETE"],
            )
        )

    return app
