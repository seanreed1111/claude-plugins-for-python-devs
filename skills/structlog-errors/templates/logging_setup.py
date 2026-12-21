"""Configure structlog once, in the composition root. Every log line gets the same shape.

The arguments to configure_logging come from the project's one Settings object (pydantic-settings),
never from os.environ.
"""

import logging
import shlex
import sys
import uuid
from typing import Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger


def add_otel_ids(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """If OpenTelemetry is installed and a span is active, log its trace and span ids."""
    try:
        from opentelemetry import trace
    except ImportError:
        return event_dict
    ctx = trace.get_current_span().get_span_context()
    if ctx.is_valid:
        event_dict["trace_id"] = format(ctx.trace_id, "032x")
        event_dict["span_id"] = format(ctx.span_id, "016x")
    return event_dict


def configure_logging(*, json: bool, level: int = logging.INFO) -> None:
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        add_otel_ids,
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: Processor
    if json:
        # Structured tracebacks WITHOUT local variables: locals can hold secrets.
        shared.append(
            structlog.processors.ExceptionRenderer(
                structlog.tracebacks.ExceptionDictTransformer(show_locals=False)
            )
        )
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[*shared, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(sys.stderr),
        cache_logger_on_first_use=True,
    )


def bind_run(argv: list[str], **fields: Any) -> str:
    """Bind run-wide context at the entry point. Returns the run's trace id."""
    # add_otel_ids replaces this per line when an OpenTelemetry span is active.
    trace_id = uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        trace_id=trace_id,
        replay_cmd=shlex.join(argv),  # the exact command that reproduces this run
        **fields,
    )
    return trace_id
