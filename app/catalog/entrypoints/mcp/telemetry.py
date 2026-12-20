"""Small structured telemetry helpers for catalog MCP calls."""

import contextvars
import json
import logging

correlation_id_context: contextvars.ContextVar[str] = contextvars.ContextVar(
    "catalog_mcp_correlation_id",
    default="unknown",
)
logger = logging.getLogger("app.catalog.mcp")


def log_tool_event(
    *,
    tool: str,
    duration_ms: float,
    status: str,
    error_code: str | None = None,
) -> None:
    """Write a JSON event without query text, product data, or credentials."""

    event: dict[str, str | float] = {
        "event": "mcp.tool.completed",
        "tool": tool,
        "duration_ms": round(duration_ms, 2),
        "status": status,
        "source": "external_api",
        "correlation_id": correlation_id_context.get(),
    }
    if error_code is not None:
        event["error_code"] = error_code
    logger.info(json.dumps(event, ensure_ascii=False, separators=(",", ":")))
