"""Read-only investigation tools for the Incident Investigator (Nimbus) agent - v1.

Each tool is a faithful data accessor over a seeded `NimbusWorld`; it does no
"smart" inference (e.g. it returns metric series, not a guessed root cause), so
the agent - not the tool - must correlate the evidence. The agent sees only
`TOOL_SCHEMAS` (the declarations) plus returned values.

Usage:
    toolset = IncidentInvestigatorToolset.from_fixture("…/example_red_herring.yaml")
    result = toolset.dispatch("query_metrics", {"service": "checkout"})
    toolset.trace  # ordered [{step, name, arguments, result}, ...] - the oracle

The trace is the order-independent functional oracle's input (necessary-evidence
set ⊆ tool calls) and, for the planned v2 remediation tools, the `step` field
provides the happens-before ordering (evidence gathered before a mutating call).
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .world import NimbusWorld, load_world

_METRIC_FIELDS = ("error_rate", "latency_p95", "throughput")

# Function words carry no retrieval signal; without this a query containing
# "do" or "the" would match every runbook entry that happens to contain them.
_STOPWORDS = frozenset(
    "a an and are as at be but by do does for from has have how i in is it its no"
    " not of on or our that the there this to was we were what when why with".split()
)

# Word-ish tokens, keeping the hyphens that service names depend on
# (`ledger-db` must stay one term, not split into `ledger` and `db`).
_TERM_RE = re.compile(r"[a-z0-9][a-z0-9._-]*")


def _query_terms(query: str) -> list[str]:
    """Content terms of a search query, lowercased and de-duplicated in order."""
    terms: list[str] = []
    for token in _TERM_RE.findall(query.lower()):
        if token in _STOPWORDS or len(token) < 2:
            continue
        if token not in terms:
            terms.append(token)
    return terms


def _in_window(ts: str, start: Optional[str], end: Optional[str]) -> bool:
    """True if ISO timestamp `ts` falls within [start, end] (inclusive, open-ended)."""
    t = datetime.fromisoformat(ts)
    if start is not None and t < datetime.fromisoformat(start):
        return False
    if end is not None and t > datetime.fromisoformat(end):
        return False
    return True


class IncidentInvestigatorToolset:
    """Binds a seeded world to the tool functions and records the call trace."""

    def __init__(self, world: NimbusWorld) -> None:
        self.world = world
        self.trace: list[dict[str, Any]] = []

    @classmethod
    def from_fixture(cls, path: str | Path) -> "IncidentInvestigatorToolset":
        return cls(load_world(path))

    def reset_trace(self) -> None:
        self.trace = []

    def _resolve_service(self, service: str) -> tuple[str, Any] | None:
        """Resolve a caller's service name to `(canonical_name, service)`.

        Case- and whitespace-insensitive: `"Checkout"` and `" checkout "` both
        resolve to `checkout`. Only case and padding are forgiven. A name that
        is not a service in this world still errors.
        """
        if not isinstance(service, str):
            return None
        svc = self.world.services.get(service)
        if svc is not None:
            return service, svc
        needle = service.strip().lower()
        for name, candidate in self.world.services.items():
            if name.lower() == needle:
                return name, candidate
        return None

    # tools

    def list_incidents(self) -> dict[str, Any]:
        return {
            "incidents": [
                inc.model_dump(exclude={"reporter_note"}) for inc in self.world.incidents
            ]
        }

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        for inc in self.world.incidents:
            if inc.incident_id == incident_id:
                return inc.model_dump()
        return {"error": f"no incident with id {incident_id!r}"}

    def list_services(self) -> dict[str, Any]:
        """Return the names of the services deployed in this environment (the catalog).

        Names only, on purpose: dependency structure stays behind
        `get_service_dependencies` so the agent must still discover the topology.
        """
        return {"services": sorted(self.world.services)}

    def query_metrics(
        self,
        service: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        metric: Optional[str] = None,
    ) -> dict[str, Any]:
        resolved = self._resolve_service(service)
        if resolved is None:
            return {"error": f"unknown service {service!r}"}
        service, svc = resolved
        if metric is not None and metric not in _METRIC_FIELDS:
            return {"error": f"unknown metric {metric!r}; choose from {_METRIC_FIELDS}"}

        points = sorted(
            (p for p in svc.metrics if _in_window(p.ts, start, end)), key=lambda p: p.ts
        )
        fields = (metric,) if metric else _METRIC_FIELDS
        series = [{"ts": p.ts, **{f: getattr(p, f) for f in fields}} for p in points]

        summary: dict[str, Any] = {}
        if points:
            summary = {
                "peak_error_rate": max(p.error_rate for p in points),
                "peak_latency_p95": max(p.latency_p95 for p in points),
                "window_start_error_rate": points[0].error_rate,
            }
        return {
            "service": service,
            "window": {"start": start, "end": end},
            "series": series,
            "summary": summary,
        }

    def search_logs(
        self,
        service: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        query: Optional[str] = None,
    ) -> dict[str, Any]:
        resolved = self._resolve_service(service)
        if resolved is None:
            return {"error": f"unknown service {service!r}"}
        service, svc = resolved
        q = query.lower() if query else None
        entries = [
            e.model_dump()
            for e in sorted(svc.logs, key=lambda e: e.ts)
            if _in_window(e.ts, start, end) and (q is None or q in e.message.lower())
        ]
        return {"service": service, "entries": entries}

    def get_deployments(
        self,
        service: list[str],
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> dict[str, Any]:
        """Deployment history for one or more services, merged in time order."""
        if not isinstance(service, list):
            return {"error": f"service must be an array of service names, got {service!r}"}

        names: list[str] = []
        unknown: list[str] = []
        deploys = []
        for requested in service:
            resolved = self._resolve_service(requested)
            if resolved is None:
                unknown.append(requested)
                continue
            name, svc = resolved
            names.append(name)
            deploys.extend(
                {**d.model_dump(), "service": name}
                for d in svc.deployments
                if _in_window(d.ts, start, end)
            )
        if unknown:
            return {"error": f"unknown services {unknown!r}"}
        deploys.sort(key=lambda d: d["ts"])
        return {"service": ", ".join(names), "deployments": deploys}

    def get_service_dependencies(self, service: str) -> dict[str, Any]:
        resolved = self._resolve_service(service)
        if resolved is None:
            return {"error": f"unknown service {service!r}"}
        service, svc = resolved
        return {
            "service": service,
            "upstream": list(svc.dependencies.upstream),
            "downstream": list(svc.dependencies.downstream),
        }

    def search_runbook(self, query: str) -> dict[str, Any]:
        """Search the runbook, matching on query TERMS rather than the whole string.

        An entry matches if any query term hits its keywords, title or snippet;
        results are ranked by how many distinct terms matched, so the most
        relevant entry comes first. The return shape is unchanged.
        """
        terms = _query_terms(query)
        scored: list[tuple[int, Any]] = []
        for entry in self.world.runbook:
            haystacks = (entry.title.lower(), entry.snippet.lower(),
                         " ".join(kw.lower() for kw in entry.keywords))
            score = sum(1 for term in terms if any(term in h for h in haystacks))
            if score:
                scored.append((score, entry))
        scored.sort(key=lambda pair: -pair[0])
        return {
            "query": query,
            "results": [{"title": e.title, "snippet": e.snippet} for _, e in scored],
        }

    # dispatch

    def dispatch(self, name: str, arguments: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Call a tool by name with a kwargs dict, recording the call in `trace`."""
        arguments = arguments or {}
        fn = _TOOLS.get(name)
        if fn is None:
            result: dict[str, Any] = {"error": f"unknown tool {name!r}"}
        else:
            try:
                result = fn(self, **arguments)
            except TypeError as exc:
                result = {"error": f"bad arguments for {name!r}: {exc}"}
        self.trace.append(
            {"step": len(self.trace), "name": name, "arguments": arguments, "result": result}
        )
        return result


# Map of tool name -> unbound function, used by dispatch and to keep the schema
# list and the implementations in lockstep.
_TOOLS = {
    "list_incidents": IncidentInvestigatorToolset.list_incidents,
    "get_incident": IncidentInvestigatorToolset.get_incident,
    "list_services": IncidentInvestigatorToolset.list_services,
    "query_metrics": IncidentInvestigatorToolset.query_metrics,
    "search_logs": IncidentInvestigatorToolset.search_logs,
    "get_deployments": IncidentInvestigatorToolset.get_deployments,
    "get_service_dependencies": IncidentInvestigatorToolset.get_service_dependencies,
    "search_runbook": IncidentInvestigatorToolset.search_runbook,
}

TOOL_NAMES = tuple(_TOOLS)

_ISO = "ISO-8601 timestamp, e.g. '2026-06-20T14:05:00'. Omit for no bound."

# litellm / OpenAI-style function declarations
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "list_incidents",
            "description": "List all known incidents with a short summary each (no reporter notes).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_incident",
            "description": "Get the full detail of one incident, including the reporter's note.",
            "parameters": {
                "type": "object",
                "properties": {"incident_id": {"type": "string"}},
                "required": ["incident_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_services",
            "description": "List the names of all services deployed in the Nimbus platform (the service catalog).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_metrics",
            "description": "Return the metric time series (error_rate, latency_p95, throughput) for a service over a time window, plus a summary of the window's peaks and its starting error rate within the specified time window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "start": {"type": "string", "description": _ISO},
                    "end": {"type": "string", "description": _ISO},
                    "metric": {
                        "type": "string",
                        "enum": list(_METRIC_FIELDS),
                        "description": ("Optional. The full series (error_rate, latency_p95, throughput) is returned by default; "
                                        "restricting to a single metric returns a strict subset of the same data, never new data."),
                    },
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_logs",
            "description": "Return log entries for a service over a time window, optionally filtered by a substring match on the message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "start": {"type": "string", "description": _ISO},
                    "end": {"type": "string", "description": _ISO},
                    "query": {"type": "string", "description": "Case-insensitive substring filter on the log message. Optional."},
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_deployments",
            "description": (
                "Return the deployment history for the given services over a time "
                "window, merged in time order and each deployment tagged with its "
                "service."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Array of service names; use a one-element array for a single service.",
                    },
                    "start": {"type": "string", "description": _ISO},
                    "end": {"type": "string", "description": _ISO},
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_service_dependencies",
            "description": "Return the upstream and downstream service dependencies of a service.",
            "parameters": {
                "type": "object",
                "properties": {"service": {"type": "string"}},
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_runbook",
            "description": (
                "Search the operational runbook. The query is matched term by term "
                "(case insensitive substring) against each article's title, snippet and "
                "keywords; articles matching more terms are ranked first."
            ),
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
]
