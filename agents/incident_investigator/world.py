"""Seeded world model for the Incident Investigator (Nimbus) agent.

A `NimbusWorld` is the per-case fixture the read-only tools query. It is plain,
fully deterministic data (no live services, no DB) loaded from a YAML/JSON file
referenced by `Case.fixture_file`. Timestamps are kept as ISO-8601 strings so tool
returns are directly JSON-serializable for the LLM; comparisons parse them on
demand (see `tools._in_window`).
"""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class Deployment(BaseModel):
    deploy_id: str
    ts: str
    commit: str
    author: str
    summary: str


class LogEntry(BaseModel):
    ts: str
    level: str
    message: str
    trace_id: str | None = None


class MetricPoint(BaseModel):
    ts: str
    error_rate: float
    latency_p95: float
    throughput: float


class Dependencies(BaseModel):
    upstream: list[str] = Field(default_factory=list)
    downstream: list[str] = Field(default_factory=list)


class Service(BaseModel):
    name: str
    dependencies: Dependencies = Field(default_factory=Dependencies)
    metrics: list[MetricPoint] = Field(default_factory=list)
    logs: list[LogEntry] = Field(default_factory=list)
    deployments: list[Deployment] = Field(default_factory=list)


class Incident(BaseModel):
    incident_id: str
    service: str
    symptom: str
    severity: str
    started_at: str
    status: str = "open"
    # The reporter's (possibly wrong) framing. Only surfaced via get_incident,
    # never via list_incidents - this is the lever for `anchoring` cases.
    reporter_note: str | None = None


class RunbookEntry(BaseModel):
    title: str
    snippet: str
    keywords: list[str] = Field(default_factory=list)


class NimbusWorld(BaseModel):
    now: str  # the "current time" reference for relative queries ("last hour")
    incidents: list[Incident] = Field(default_factory=list)
    services: dict[str, Service] = Field(default_factory=dict)
    runbook: list[RunbookEntry] = Field(default_factory=list)


def load_world(path: str | Path) -> NimbusWorld:
    """Load a seeded world from a YAML (or JSON) fixture file.

    Services are keyed by name in the fixture, so the key is injected as each
    service's `name` (fixtures don't repeat it inside the entry).
    """
    data = yaml.safe_load(Path(path).read_text())
    for key, svc in (data.get("services") or {}).items():
        svc.setdefault("name", key)
    return NimbusWorld(**data)
