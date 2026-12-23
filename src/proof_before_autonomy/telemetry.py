"""Tracing that explains a decision without copying clinical text.

Each step becomes an OpenTelemetry span and a small stored record. Only the
attribute names listed here are kept, long strings are dropped, and exception
messages are never recorded, so a document or a prompt cannot be traced by
accident (ADR-0010). Without an OpenTelemetry SDK configured the spans are
no-ops, and the stored records still work.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from opentelemetry import trace as otel

from proof_before_autonomy.domain.models import TraceStep

AttributeValue = str | int | float | bool

#: To trace something new, add its name here and check that it holds no content.
ALLOWED_ATTRIBUTES = frozenset(
    {
        "attempt", "codes", "documents", "error", "injection_flags", "model_id", "problems",
        "recommendation", "results", "rule_id", "rules_version", "status",
        "versions_considered",
    }
)  # fmt: skip
_MAX_ATTRIBUTE_LENGTH = 120
_tracer = otel.get_tracer("proof_before_autonomy")


class _Step:
    """Mutable handle for a step while it is running."""

    def __init__(self, attributes: dict[str, AttributeValue]) -> None:
        self.status: Literal["ok", "flagged", "failed"] = "ok"
        self.attributes: dict[str, AttributeValue] = {}
        self.set(**attributes)

    def set(self, **attributes: AttributeValue) -> None:
        for key, value in attributes.items():
            too_long = isinstance(value, str) and len(value) > _MAX_ATTRIBUTE_LENGTH
            if key in ALLOWED_ATTRIBUTES and not too_long:
                self.attributes[key] = value

    def flag(self) -> None:
        self.status = "flagged"

    def fail(self, **attributes: AttributeValue) -> None:
        self.status = "failed"
        self.set(**attributes)


class TraceRecorder:
    """Collects the steps of one assessment under a single trace ID."""

    def __init__(self) -> None:
        self.trace_id = uuid.uuid4().hex
        self._steps: list[TraceStep] = []

    @property
    def steps(self) -> tuple[TraceStep, ...]:
        return tuple(self._steps)

    @contextmanager
    def step(self, name: str, **attributes: AttributeValue) -> Iterator[_Step]:
        handle = _Step(attributes)
        started = time.perf_counter()
        with _tracer.start_as_current_span(
            name, record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                yield handle
            except Exception:
                handle.status = "failed"
                raise
            finally:
                span.set_attributes({**handle.attributes, "pba.trace_id": self.trace_id})
                self._steps.append(
                    TraceStep(
                        name=name,
                        status=handle.status,
                        duration_ms=round((time.perf_counter() - started) * 1000, 3),
                        attributes=handle.attributes,
                    )
                )
