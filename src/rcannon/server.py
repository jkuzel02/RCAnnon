"""FastAPI ASGI application and optional local-only FastMCP server."""

from contextlib import AsyncExitStack, asynccontextmanager
import hmac
import ipaddress
import json
import logging
import time
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
import httpx
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.routing import Route

from rcannon.config import Settings
from rcannon.contracts import (
    ALL_NAMESPACES,
    EvidenceRow,
    NonBlankText,
    RCAReport,
    TimeWindow,
    TopologyDiagram,
    Workflow,
)
from rcannon.logging_config import RCANNON_LOG_FORMAT, UTCFormatter
from rcannon.service import (
    ConfigurationError,
    InvalidInputError,
    ModelSelectionError,
    NamespaceDeniedError,
    RCAnnonService,
    UpstreamError,
)
import rcannon.ui as rcannon_ui
from rcannon.ui import load_ui_asset, render_ui_page


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_BRIDGE_CLIENT_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fc00::/7"),
)
_INTERNAL_API_BASE_URL = "http://rcannon.internal"
_UI_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "font-src 'self'; "
    "img-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)
_UI_COMMON_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": _UI_CSP,
}
_UI_JSON_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}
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
        handler.setFormatter(UTCFormatter(RCANNON_LOG_FORMAT))
        pkg_logger.addHandler(handler)
    return pkg_logger


def _duration_ms(started: float) -> float:
    return max(0.0, round((time.perf_counter() - started) * 1000.0, 1))


def _route_path(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else "unknown"


_SAFE_UPSTREAM_CODES = frozenset({ModelSelectionError.code})


def _error_reason(exc: Exception) -> str:
    if isinstance(exc, InvalidInputError):
        return "invalid_input"
    if isinstance(exc, NamespaceDeniedError):
        return "namespace_denied"
    if isinstance(exc, ConfigurationError):
        return "configuration_error"
    if isinstance(exc, ModelSelectionError):
        return exc.code
    if isinstance(exc, UpstreamError):
        return "upstream_error"
    return "unexpected_error"


def _ui_status_reason(
    status_code: int, code: object | None = None
) -> str:
    if (
        status_code == 502
        and isinstance(code, str)
        and code in _SAFE_UPSTREAM_CODES
    ):
        return code
    if status_code == 400:
        return "invalid_input"
    if status_code == 401:
        return "unauthorized"
    if status_code == 403:
        return "namespace_denied"
    if status_code == 422:
        return "validation_failed"
    if status_code == 502:
        return "upstream_error"
    if status_code == 503:
        return "configuration_error"
    if status_code >= 500:
        return "unexpected_error"
    return "client_error"


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: NonBlankText = ALL_NAMESPACES
    incident: NonBlankText
    workflow: Workflow | None = None
    time_window: TimeWindow | None = None


class DefaultWorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: Workflow


class AnalyzeResponse(BaseModel):
    workflow: Workflow
    report: str | RCAReport
    topology: TopologyDiagram | None = None
    evidence_rows: list[EvidenceRow] | None = None


class UIAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: str = ALL_NAMESPACES
    incident: NonBlankText
    workflow: Workflow | None = None


def _parse_host_header(host: str | None) -> tuple[str, int | None] | None:
    if not host:
        return None
    stripped = host.strip()
    if not stripped or any(ch.isspace() for ch in stripped):
        return None
    try:
        parsed = urlsplit(f"http://{stripped}")
        port = parsed.port
    except ValueError:
        return None
    if (
        not parsed.hostname
        or port == 0
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path != ""
        or parsed.query != ""
        or parsed.fragment != ""
    ):
        return None
    return parsed.hostname.lower(), port


def _parse_origin_header(
    origin: str | None,
) -> tuple[str, str, int | None] | None:
    if not origin:
        return None
    stripped = origin.strip()
    if not stripped or any(ch.isspace() for ch in stripped):
        return None
    try:
        parsed = urlsplit(stripped)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or port == 0
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path != ""
        or parsed.query != ""
        or parsed.fragment != ""
    ):
        return None
    return parsed.scheme.lower(), parsed.hostname.lower(), port


def _origin_matches_host(
    origin: str,
    host: str,
    *,
    request_scheme: str,
    allow_remote_ui: bool,
) -> bool:
    parsed_host = _parse_host_header(host)
    parsed_origin = _parse_origin_header(origin)
    if parsed_host is None or parsed_origin is None:
        return False
    host_name, host_port = parsed_host
    origin_scheme, origin_name, origin_port = parsed_origin
    if origin_name != host_name:
        return False
    if not allow_remote_ui:
        if host_name not in _LOCAL_HOSTS:
            return False
        if origin_scheme != request_scheme.lower():
            return False
        default_port = 443 if origin_scheme == "https" else 80
        return (origin_port or default_port) == (host_port or default_port)
    origin_default = 443 if origin_scheme == "https" else 80
    origin_effective = origin_port or origin_default
    if host_port is not None:
        return origin_effective == host_port
    return origin_effective == origin_default


def _is_strict_json_content_type(content_types: list[str]) -> bool:
    if len(content_types) != 1:
        return False
    parts = [part.strip() for part in content_types[0].split(";")]
    if not parts or parts[0].lower() != "application/json":
        return False
    for param in parts[1:]:
        if not param:
            return False
        key, sep, val = param.partition("=")
        if not sep or key.strip().lower() != "charset":
            return False
        charset = val.strip().strip('"').lower()
        if charset != "utf-8":
            return False
    return True


def _parse_client_ip(
    client: tuple[str, int] | None,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not client or not isinstance(client[0], str):
        return None
    try:
        addr = ipaddress.ip_address(client[0])
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def _is_loopback_client(client: tuple[str, int] | None) -> bool:
    addr = _parse_client_ip(client)
    return addr is not None and addr.is_loopback


def _is_bridge_client(client: tuple[str, int] | None) -> bool:
    addr = _parse_client_ip(client)
    if addr is None:
        return False
    if addr.is_loopback:
        return True
    return any(
        addr.version == net.version and addr in net
        for net in _BRIDGE_CLIENT_NETWORKS
    )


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

        response_started = False

        async def _send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self._app(scope, receive, _send)
        except Exception as exc:
            logger.error(
                "Local MCP request failed reason=unexpected_error "
                "error_type=%s",
                type(exc).__name__,
            )
            if not response_started:
                response = JSONResponse(
                    status_code=500,
                    content={"detail": "Internal server error."},
                )
                await response(scope, receive, send)


class _UnexpectedErrorMiddleware:
    """Consume unexpected HTTP errors with sanitized 500 responses."""

    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(
        self, scope: dict[str, Any], receive: Any, send: Any
    ) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        response_started = False

        async def _send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self._app(scope, receive, _send)
        except Exception as exc:
            request = Request(scope)
            path = _route_path(request)
            if path == "/" or path.startswith("/ui/"):
                ui_started = getattr(request.state, "ui_started", None)
                if isinstance(ui_started, float):
                    logger.error(
                        "Web UI request failed path=%s status=500 "
                        "reason=unexpected_error error_type=%s "
                        "duration_ms=%.1f",
                        path,
                        type(exc).__name__,
                        _duration_ms(ui_started),
                    )
                else:
                    logger.error(
                        "Web UI request failed path=%s status=500 "
                        "reason=unexpected_error error_type=%s",
                        path,
                        type(exc).__name__,
                    )
                response = JSONResponse(
                    status_code=500,
                    content={"detail": "Internal server error."},
                    headers=_UI_JSON_HEADERS,
                )
            else:
                logger.error(
                    "REST request failed path=%s status=500 "
                    "reason=unexpected_error error_type=%s",
                    path,
                    type(exc).__name__,
                )
                response = JSONResponse(
                    status_code=500,
                    content={"detail": "Internal server error."},
                )
            if not response_started:
                await response(scope, receive, send)


def _build_mcp(service: RCAnnonService) -> FastMCP:
    mcp = FastMCP("rcannon", mask_error_details=True)

    @mcp.tool()
    async def analyze_incident(
        incident: str,
        namespace: str = ALL_NAMESPACES,
        workflow: str | None = None,
    ) -> dict[str, Any]:
        """Analyze a Kubernetes incident (all namespaces by default)."""
        started = time.perf_counter()
        logger.info("MCP tool started tool=analyze_incident")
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
    async def collect_evidence(
        namespace: str = ALL_NAMESPACES,
    ) -> dict[str, Any]:
        """Collect redacted evidence (defaults to all namespaces)."""
        started = time.perf_counter()
        logger.info("MCP tool started tool=collect_evidence")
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


class UIForbiddenError(Exception):
    """Raised when a UI request fails locality or origin checks."""


class UIMediaTypeError(Exception):
    """Raised when a Web UI submission is not strict JSON."""


def create_app(
    settings: Settings | None = None,
    *,
    service: RCAnnonService | None = None,
) -> FastAPI:
    """Create the RCAnnon ASGI application."""
    _configure_logging()
    if settings is None:
        try:
            resolved_settings = Settings.from_env()
        except ValueError:
            logger.error(
                "RCAnnon service startup failed stage=settings "
                "error_type=ValueError"
            )
            raise
        except Exception as exc:
            logger.error(
                "RCAnnon service startup failed stage=settings error_type=%s",
                type(exc).__name__,
            )
            raise RuntimeError(
                "RCAnnon service settings failed to load."
            ) from None
    else:
        resolved_settings = settings

    owns_service = service is None
    try:
        shared_service = (
            RCAnnonService(resolved_settings) if service is None else service
        )
        mcp_app: Any | None = None
        if resolved_settings.enable_local_mcp:
            mcp = _build_mcp(shared_service)
            mcp_app = mcp.http_app(path="/mcp", stateless_http=True)
    except ConfigurationError as exc:
        logger.error(
            "RCAnnon service startup failed stage=initialization "
            "error_type=%s",
            type(exc).__name__,
        )
        raise ConfigurationError(str(exc)) from None
    except Exception as exc:
        logger.error(
            "RCAnnon service startup failed stage=initialization "
            "error_type=%s",
            type(exc).__name__,
        )
        raise RuntimeError(
            "RCAnnon service initialization failed."
        ) from None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stack = AsyncExitStack()
        try:
            if mcp_app is not None:
                await stack.enter_async_context(mcp_app.lifespan(app))
        except Exception as exc:
            logger.error(
                "RCAnnon service startup failed stage=lifespan error_type=%s",
                type(exc).__name__,
            )
            try:
                await stack.aclose()
            except Exception as close_exc:
                logger.error(
                    "RCAnnon service shutdown failed stage=lifespan "
                    "error_type=%s",
                    type(close_exc).__name__,
                )
            if isinstance(exc, ConfigurationError):
                raise ConfigurationError(str(exc)) from None
            raise RuntimeError("RCAnnon service startup failed.") from None

        logger.info(
            "RCAnnon service started default_workflow=%s "
            "local_mcp_enabled=%s remote_ui_allowed=%s "
            "ui_loopback_publish=%s allowed_namespaces=%d "
            "kubeconfig_configured=%s api_token_configured=%s "
            "openai_api_key_configured=%s",
            shared_service.get_default_workflow().value,
            resolved_settings.enable_local_mcp,
            resolved_settings.allow_remote_ui,
            resolved_settings.ui_loopback_publish,
            len(resolved_settings.allowed_namespaces),
            resolved_settings.rca_kubeconfig_file is not None,
            bool(resolved_settings.rcannon_api_token),
            bool(resolved_settings.openai_api_key),
        )
        try:
            yield
        finally:
            shutdown_failed = False
            if owns_service:
                try:
                    await shared_service.close()
                except Exception as exc:
                    shutdown_failed = True
                    logger.error(
                        "RCAnnon service shutdown failed "
                        "stage=service_close error_type=%s",
                        type(exc).__name__,
                    )
            try:
                await stack.aclose()
            except Exception as exc:
                shutdown_failed = True
                logger.error(
                    "RCAnnon service shutdown failed stage=lifespan "
                    "error_type=%s",
                    type(exc).__name__,
                )
            if shutdown_failed:
                raise RuntimeError(
                    "RCAnnon service shutdown failed."
                ) from None
            logger.info("RCAnnon service stopped")

    app = FastAPI(
        title="RCAnnon",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(_UnexpectedErrorMiddleware)

    def require_bearer_auth(
        authorization: Annotated[str | None, Header()] = None,
    ) -> None:
        expected = resolved_settings.rcannon_api_token
        if not expected:
            logger.error(
                "Configuration check failed reason=api_token_not_configured"
            )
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
        reason = _error_reason(exc)
        logger.error(
            "REST request failed path=%s status=502 reason=%s",
            _route_path(request),
            reason,
        )
        content: dict[str, str] = {"detail": str(exc)}
        if exc.code is not None:
            content["code"] = exc.code
        return JSONResponse(status_code=502, content=content)

    @app.exception_handler(UIForbiddenError)
    async def handle_ui_forbidden(
        request: Request, exc: UIForbiddenError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={"detail": str(exc)},
            headers=_UI_JSON_HEADERS,
        )

    @app.exception_handler(UIMediaTypeError)
    async def handle_ui_media_type(
        request: Request, exc: UIMediaTypeError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=415,
            content={"detail": str(exc)},
            headers=_UI_JSON_HEADERS,
        )

    def _log_ui_rejection(
        request: Request, reason: str, started: float | None = None
    ) -> None:
        if started is None:
            logger.warning(
                "Web UI request rejected path=%s status=403 reason=%s",
                _route_path(request),
                reason,
            )
        else:
            logger.warning(
                "Web UI request rejected path=%s status=403 reason=%s "
                "duration_ms=%.1f",
                _route_path(request),
                reason,
                _duration_ms(started),
            )

    def require_ui_access(
        request: Request,
        *,
        require_same_origin: bool,
        started: float | None = None,
    ) -> None:
        allow_remote = resolved_settings.allow_remote_ui
        allow_bridge = resolved_settings.ui_loopback_publish
        client = request.scope.get("client")
        client_allowed = (
            allow_remote
            or _is_loopback_client(client)
            or (allow_bridge and _is_bridge_client(client))
        )
        if not client_allowed:
            _log_ui_rejection(request, "non_loopback_client", started)
            raise UIForbiddenError(
                "Web UI access is restricted to localhost."
            )

        hosts = request.headers.getlist("host")
        parsed_host = (
            _parse_host_header(hosts[0]) if len(hosts) == 1 else None
        )
        if parsed_host is None or (
            not allow_remote and parsed_host[0] not in _LOCAL_HOSTS
        ):
            _log_ui_rejection(request, "invalid_host", started)
            raise UIForbiddenError(
                "Web UI request has an invalid Host header."
            )

        origins = request.headers.getlist("origin")
        if len(origins) > 1:
            _log_ui_rejection(request, "invalid_origin", started)
            raise UIForbiddenError(
                "Cross-origin Web UI request rejected."
            )

        if require_same_origin:
            if len(origins) != 1 or not _origin_matches_host(
                origins[0],
                hosts[0],
                request_scheme=request.url.scheme,
                allow_remote_ui=allow_remote,
            ):
                _log_ui_rejection(request, "invalid_origin", started)
                raise UIForbiddenError(
                    "Cross-origin Web UI request rejected."
                )
            fetch_sites = request.headers.getlist("sec-fetch-site")
            if len(fetch_sites) > 1 or (
                len(fetch_sites) == 1
                and fetch_sites[0].strip().lower() != "same-origin"
            ):
                _log_ui_rejection(request, "invalid_fetch_site", started)
                raise UIForbiddenError(
                    "Cross-origin Web UI request rejected."
                )
        elif len(origins) == 1 and not _origin_matches_host(
            origins[0],
            hosts[0],
            request_scheme=request.url.scheme,
            allow_remote_ui=allow_remote,
        ):
            _log_ui_rejection(request, "invalid_origin", started)
            raise UIForbiddenError(
                "Cross-origin Web UI request rejected."
            )

    @app.get("/", include_in_schema=False)
    async def ui_index(request: Request) -> HTMLResponse:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        namespaces = await shared_service.list_namespaces()
        document = render_ui_page(
            allowed_namespaces=namespaces,
            workflows=shared_service.list_workflows(),
            default_workflow=shared_service.get_default_workflow(),
            kubeconfig_configured=(
                resolved_settings.rca_kubeconfig_file is not None
            ),
            api_token_configured=bool(resolved_settings.rcannon_api_token),
        )
        return HTMLResponse(
            content=document,
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/styles.css", include_in_schema=False)
    async def ui_styles(request: Request) -> Response:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        return Response(
            content=load_ui_asset("styles.css"),
            media_type="text/css; charset=utf-8",
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/app.js", include_in_schema=False)
    async def ui_script(request: Request) -> Response:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        return Response(
            content=load_ui_asset("app.js"),
            media_type="text/javascript; charset=utf-8",
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/logo.png", include_in_schema=False)
    async def ui_logo(request: Request) -> Response:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        return Response(
            content=rcannon_ui.load_ui_logo(),
            media_type="image/png",
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/fonts/{font_name}", include_in_schema=False)
    async def ui_font(request: Request, font_name: str) -> Response:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        font_bytes = rcannon_ui.load_ui_font(font_name)
        if font_bytes is None:
            return JSONResponse(
                status_code=404,
                content={"detail": "Font not found."},
                headers=_UI_JSON_HEADERS,
            )
        return Response(
            content=font_bytes,
            media_type="font/woff2",
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/icons/{icon_name}", include_in_schema=False)
    async def ui_icon(request: Request, icon_name: str) -> Response:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=False, started=started
        )
        loader = getattr(rcannon_ui, "load_ui_icon", None)
        svg_bytes = loader(icon_name) if callable(loader) else None
        if svg_bytes is None:
            return JSONResponse(
                status_code=404,
                content={"detail": "Icon not found."},
                headers=_UI_JSON_HEADERS,
            )
        return Response(
            content=svg_bytes,
            media_type="image/svg+xml",
            headers=_UI_COMMON_HEADERS,
        )

    @app.post("/ui/analyze", include_in_schema=False)
    async def ui_analyze(request: Request) -> JSONResponse:
        started = time.perf_counter()
        request.state.ui_started = started
        require_ui_access(
            request, require_same_origin=True, started=started
        )
        if not _is_strict_json_content_type(
            request.headers.getlist("content-type")
        ):
            logger.warning(
                "Web UI request failed path=/ui/analyze status=415 "
                "reason=unsupported_media_type duration_ms=%.1f",
                _duration_ms(started),
            )
            raise UIMediaTypeError("Content-Type must be application/json.")

        try:
            raw_body = await request.body()
            raw_payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning(
                "Web UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed duration_ms=%.1f",
                _duration_ms(started),
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request payload."},
                headers=_UI_JSON_HEADERS,
            )

        if not isinstance(raw_payload, dict):
            logger.warning(
                "Web UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed duration_ms=%.1f",
                _duration_ms(started),
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request payload."},
                headers=_UI_JSON_HEADERS,
            )

        try:
            parsed = UIAnalyzeRequest.model_validate(raw_payload)
        except ValidationError:
            logger.warning(
                "Web UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed duration_ms=%.1f",
                _duration_ms(started),
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request payload."},
                headers=_UI_JSON_HEADERS,
            )

        requested_workflow = (
            parsed.workflow.value
            if parsed.workflow is not None
            else shared_service.get_default_workflow().value
        )

        if not parsed.namespace.strip():
            if resolved_settings.allowed_namespaces:
                logger.warning(
                    "Web UI request failed path=/ui/analyze status=422 "
                    "reason=validation_failed duration_ms=%.1f",
                    _duration_ms(started),
                )
                return JSONResponse(
                    status_code=422,
                    content={"detail": "Invalid request payload."},
                    headers=_UI_JSON_HEADERS,
                )
            logger.info(
                "Web UI request started path=/ui/analyze workflow=%s",
                requested_workflow,
            )
            if not resolved_settings.rcannon_api_token:
                logger.error(
                    "Configuration check failed "
                    "reason=api_token_not_configured"
                )
                detail = "RCANNON_API_TOKEN is not configured."
            elif shared_service.is_kubeconfig_missing():
                logger.error(
                    "Configuration check failed "
                    "reason=kubeconfig_not_configured"
                )
                detail = "RCA_KUBECONFIG_FILE is not configured."
            else:
                logger.error(
                    "Configuration check failed "
                    "reason=allowed_namespaces_not_configured"
                )
                detail = "RCANNON_ALLOWED_NAMESPACES is not configured."
            logger.error(
                "Web UI request failed path=/ui/analyze status=503 "
                "reason=configuration_error duration_ms=%.1f",
                _duration_ms(started),
            )
            return JSONResponse(
                status_code=503,
                content={"detail": detail},
                headers=_UI_JSON_HEADERS,
            )

        logger.info(
            "Web UI request started path=/ui/analyze workflow=%s",
            requested_workflow,
        )

        upstream_payload: dict[str, Any] = {
            "namespace": parsed.namespace,
            "incident": parsed.incident,
        }
        if parsed.workflow is not None:
            upstream_payload["workflow"] = parsed.workflow.value

        dispatch_headers = {"Accept": "application/json"}
        if resolved_settings.rcannon_api_token:
            dispatch_headers["Authorization"] = (
                f"Bearer {resolved_settings.rcannon_api_token}"
            )

        transport = httpx.ASGITransport(
            app=app,
            raise_app_exceptions=False,
        )
        try:
            async with httpx.AsyncClient(
                transport=transport,
                base_url=_INTERNAL_API_BASE_URL,
                follow_redirects=False,
            ) as internal_client:
                upstream = await internal_client.post(
                    "/api/analyze",
                    json=upstream_payload,
                    headers=dispatch_headers,
                )
        except Exception as exc:
            logger.error(
                "Web UI request failed path=/ui/analyze status=500 "
                "reason=unexpected_error error_type=%s duration_ms=%.1f",
                type(exc).__name__,
                _duration_ms(started),
            )
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error."},
                headers=_UI_JSON_HEADERS,
            )

        try:
            response_body = upstream.json()
        except ValueError:
            response_body = {"detail": "Internal server error."}
        if not isinstance(response_body, dict):
            response_body = {"detail": "Internal server error."}

        if 200 <= upstream.status_code < 300:
            completed_workflow = (
                response_body.get("workflow")
                if isinstance(response_body.get("workflow"), str)
                else requested_workflow
            )
            logger.info(
                "Web UI request completed path=/ui/analyze status=%d "
                "workflow=%s duration_ms=%.1f",
                upstream.status_code,
                completed_workflow,
                _duration_ms(started),
            )
        elif 400 <= upstream.status_code < 500:
            logger.warning(
                "Web UI request failed path=/ui/analyze status=%d "
                "reason=%s duration_ms=%.1f",
                upstream.status_code,
                _ui_status_reason(upstream.status_code),
                _duration_ms(started),
            )
        else:
            logger.error(
                "Web UI request failed path=/ui/analyze status=%d "
                "reason=%s duration_ms=%.1f",
                upstream.status_code,
                _ui_status_reason(
                    upstream.status_code, response_body.get("code")
                ),
                _duration_ms(started),
            )

        return JSONResponse(
            status_code=upstream.status_code,
            content=response_body,
            headers=_UI_JSON_HEADERS,
        )

    auth_dep = [Depends(require_bearer_auth)]

    @app.get("/api/health", dependencies=auth_dep)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/namespaces", dependencies=auth_dep)
    async def list_namespaces() -> dict[str, Any]:
        return {
            "namespaces": await shared_service.list_namespaces(),
            "default": ALL_NAMESPACES,
        }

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
        requested_workflow = (
            body.workflow.value
            if body.workflow is not None
            else shared_service.get_default_workflow().value
        )
        logger.info("REST analyze started workflow=%s", requested_workflow)
        started = time.perf_counter()
        outcome = await shared_service.analyze_detailed(
            namespace=body.namespace,
            incident=body.incident,
            workflow=body.workflow,
            time_window=body.time_window,
        )
        logger.info(
            "REST analyze completed workflow=%s duration_ms=%.1f",
            outcome.workflow.value,
            _duration_ms(started),
        )
        return AnalyzeResponse(
            workflow=outcome.workflow,
            report=outcome.report,
            topology=outcome.topology,
            evidence_rows=outcome.evidence_rows,
        )

    if mcp_app is not None:
        app.router.routes.append(
            Route(
                "/mcp",
                endpoint=_LocalMCPGuardMiddleware(mcp_app),
                methods=["GET", "POST", "DELETE"],
            )
        )

    return app
