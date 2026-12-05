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
from rcannon.contracts import NonBlankText, RCAReport, TimeWindow, Workflow
from rcannon.service import (
    ConfigurationError,
    InvalidInputError,
    NamespaceDeniedError,
    RCAnnonService,
    UpstreamError,
)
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


class UIAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace: NonBlankText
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


class UIForbiddenError(Exception):
    """Raised when a UI request fails locality or origin checks."""


class UIMediaTypeError(Exception):
    """Raised when a browser UI submission is not strict JSON."""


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
                    "local_mcp_enabled=%s remote_ui_allowed=%s "
                    "ui_loopback_publish=%s "
                    "allowed_namespaces=%d kubeconfig_configured=%s",
                    shared_service.get_default_workflow().value,
                    resolved_settings.enable_local_mcp,
                    resolved_settings.allow_remote_ui,
                    resolved_settings.ui_loopback_publish,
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

    def require_ui_access(
        request: Request, *, require_same_origin: bool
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
            logger.warning(
                "Browser UI request rejected path=%s status=403 "
                "reason=non_loopback_client",
                _route_path(request),
            )
            raise UIForbiddenError(
                "Browser UI access is restricted to localhost."
            )

        hosts = request.headers.getlist("host")
        parsed_host = (
            _parse_host_header(hosts[0]) if len(hosts) == 1 else None
        )
        if parsed_host is None or (
            not allow_remote and parsed_host[0] not in _LOCAL_HOSTS
        ):
            logger.warning(
                "Browser UI request rejected path=%s status=403 "
                "reason=invalid_host",
                _route_path(request),
            )
            raise UIForbiddenError(
                "Browser UI request has an invalid Host header."
            )

        origins = request.headers.getlist("origin")
        if len(origins) > 1:
            logger.warning(
                "Browser UI request rejected path=%s status=403 "
                "reason=invalid_origin",
                _route_path(request),
            )
            raise UIForbiddenError(
                "Cross-origin browser UI request rejected."
            )

        if require_same_origin:
            if len(origins) != 1 or not _origin_matches_host(
                origins[0],
                hosts[0],
                request_scheme=request.url.scheme,
                allow_remote_ui=allow_remote,
            ):
                logger.warning(
                    "Browser UI request rejected path=%s status=403 "
                    "reason=invalid_origin",
                    _route_path(request),
                )
                raise UIForbiddenError(
                    "Cross-origin browser UI request rejected."
                )
            fetch_sites = request.headers.getlist("sec-fetch-site")
            if len(fetch_sites) > 1 or (
                len(fetch_sites) == 1
                and fetch_sites[0].strip().lower() != "same-origin"
            ):
                logger.warning(
                    "Browser UI request rejected path=%s status=403 "
                    "reason=invalid_fetch_site",
                    _route_path(request),
                )
                raise UIForbiddenError(
                    "Cross-origin browser UI request rejected."
                )
        elif len(origins) == 1 and not _origin_matches_host(
            origins[0],
            hosts[0],
            request_scheme=request.url.scheme,
            allow_remote_ui=allow_remote,
        ):
            logger.warning(
                "Browser UI request rejected path=%s status=403 "
                "reason=invalid_origin",
                _route_path(request),
            )
            raise UIForbiddenError(
                "Cross-origin browser UI request rejected."
            )

    @app.get("/", include_in_schema=False)
    async def ui_index(request: Request) -> HTMLResponse:
        require_ui_access(request, require_same_origin=False)
        document = render_ui_page(
            allowed_namespaces=resolved_settings.allowed_namespaces,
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
        require_ui_access(request, require_same_origin=False)
        return Response(
            content=load_ui_asset("styles.css"),
            media_type="text/css; charset=utf-8",
            headers=_UI_COMMON_HEADERS,
        )

    @app.get("/ui/app.js", include_in_schema=False)
    async def ui_script(request: Request) -> Response:
        require_ui_access(request, require_same_origin=False)
        return Response(
            content=load_ui_asset("app.js"),
            media_type="text/javascript; charset=utf-8",
            headers=_UI_COMMON_HEADERS,
        )

    @app.post("/ui/analyze", include_in_schema=False)
    async def ui_analyze(request: Request) -> JSONResponse:
        require_ui_access(request, require_same_origin=True)
        if not _is_strict_json_content_type(
            request.headers.getlist("content-type")
        ):
            logger.warning(
                "Browser UI request failed path=/ui/analyze status=415 "
                "reason=unsupported_media_type"
            )
            raise UIMediaTypeError("Content-Type must be application/json.")

        try:
            raw_body = await request.body()
            raw_payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning(
                "Browser UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed"
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request payload."},
                headers=_UI_JSON_HEADERS,
            )

        if not isinstance(raw_payload, dict):
            logger.warning(
                "Browser UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed"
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
                "Browser UI request failed path=/ui/analyze status=422 "
                "reason=validation_failed"
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request payload."},
                headers=_UI_JSON_HEADERS,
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

        try:
            response_body = upstream.json()
        except ValueError:
            response_body = {"detail": "Internal server error."}
        if not isinstance(response_body, dict):
            response_body = {"detail": "Internal server error."}

        return JSONResponse(
            status_code=upstream.status_code,
            content=response_body,
            headers=_UI_JSON_HEADERS,
        )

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
