"""Seeded world model for the Incident Investigator (Nimbus) agent.

A `NimbusWorld` is the per-case fixture the read-only tools query. It is plain,
fully deterministic data (no live services, no DB) loaded from a YAML/JSON file
referenced by `Case.fixture_file`. Timestamps are kept as ISO-8601 strings so tool
returns are directly JSON-serializable for the LLM; comparisons parse them on demand.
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
    reporter_note: str | None = None


class NimbusWorld(BaseModel):
    now: str  # the "current time" reference for relative queries ("last hour")
    incidents: list[Incident] = Field(default_factory=list)
    services: dict[str, Service] = Field(default_factory=dict)


def world_from_dict(data: dict) -> NimbusWorld:
    """Build a world from fixture-shaped data (services keyed by name), leaving `data` untouched."""
    services = {key: {"name": key, **svc} for key, svc in (data.get("services") or {}).items()}
    return NimbusWorld(**{**data, "services": services})


def load_world(path: str | Path) -> NimbusWorld:
    """Load a seeded world from a YAML (or JSON) fixture file."""
    return world_from_dict(yaml.safe_load(Path(path).read_text()))
