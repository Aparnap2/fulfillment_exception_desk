"""OpenTelemetry instrumentation, OTLP export (Phoenix/Jaeger), and PostgreSQL span/transaction ledger."""

import os
import time
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from sqlalchemy.orm import Session

from app.infrastructure.database.models import BusinessTransaction, TraceSpan

_TRACER_INITIALIZED = False


def get_tracer() -> trace.Tracer:
    """Return the singleton OpenTelemetry tracer, configuring OTLP export (Jaeger/Phoenix) if set."""
    global _TRACER_INITIALIZED
    if not _TRACER_INITIALIZED:
        resource = Resource.create({"service.name": "fulfillment-exception-desk-api"})
        provider = TracerProvider(resource=resource)
        raw_endpoints = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        for ep in [e.strip() for e in raw_endpoints.split(",") if e.strip()]:
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=ep)))
        trace.set_tracer_provider(provider)
        _TRACER_INITIALIZED = True
    return trace.get_tracer("fulfillment_exception_desk")


@contextmanager
def traced_span(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    agent_run_id: UUID | None,
    operation_name: str,
    attributes: dict[str, object] | None = None,
) -> Generator[dict[str, str], None, None]:
    """Execute an OpenTelemetry span and persist a correlated TraceSpan row in PostgreSQL."""
    tracer = get_tracer()
    started_at = datetime.now(UTC)
    t0 = time.monotonic()
    ctx_ids: dict[str, str] = {"trace_id": "", "span_id": ""}

    with tracer.start_as_current_span(operation_name) as span:
        span_ctx = span.get_span_context()
        trace_id = format(span_ctx.trace_id, "032x")
        span_id = format(span_ctx.span_id, "016x")
        parent_span = trace.get_current_span()
        parent_id = (
            format(parent_span.get_span_context().span_id, "016x")
            if parent_span and parent_span is not span
            else None
        )
        ctx_ids["trace_id"] = trace_id
        ctx_ids["span_id"] = span_id
        safe_attrs = {k: v for k, v in (attributes or {}).items() if isinstance(v, (str, int, float, bool))}
        for k, v in safe_attrs.items():
            span.set_attribute(k, v)
        status_str = "ok"
        try:
            yield ctx_ids
        except Exception as exc:
            status_str = f"error:{exc.__class__.__name__}"
            span.record_exception(exc)
            raise
        finally:
            dur_ms = int((time.monotonic() - t0) * 1000)
            db.add(
                TraceSpan(
                    tenant_id=tenant_id,
                    case_id=case_id,
                    agent_run_id=agent_run_id,
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=parent_id,
                    operation_name=operation_name,
                    duration_ms=dur_ms,
                    status=status_str,
                    attributes_json=safe_attrs,
                    started_at=started_at,
                )
            )
            db.flush()


def record_business_transaction(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    operation: str,
    entity_type: str,
    entity_id: str,
    actor_type: str = "agent",
    approval_id: UUID | None = None,
    outbox_id: UUID | None = None,
    external_action_id: str | None = None,
    status: str = "committed",
    trace_id: str | None = None,
) -> BusinessTransaction:
    """Record a durable domain-level mutation or external side-effect in PostgreSQL."""
    txn = BusinessTransaction(
        tenant_id=tenant_id,
        case_id=case_id,
        operation=operation,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_type=actor_type,
        approval_id=approval_id,
        outbox_id=outbox_id,
        external_action_id=external_action_id,
        status=status,
        trace_id=trace_id,
    )
    db.add(txn)
    db.flush()
    return txn
