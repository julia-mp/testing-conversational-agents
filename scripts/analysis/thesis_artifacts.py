"""Generate the results-chapter artifacts (tables .tex, figures .pdf) for the three agents.

Run: .venv/bin/python scripts/analysis/thesis_artifacts.py [prisma|incident|ledgercore ...]
Writes docs/thesis/resultados/{tabelas,figuras,quadros}/ and resultados/macros.tex. Numbers come
from storage/metrics via the deep-dive scripts (scripts/analysis/<agent>_*.py), never retyped from
the docs; every number a doc states for an artifact is re-derived and compared, and divergences
are listed at the end. Descriptive only; significance only from comparisons.csv. No API calls.
One module per agent (thesis_<agent>.py); shared style, figure and table code in thesis_style,
thesis_figures and thesis_tables.
"""

from __future__ import annotations

import sys

import thesis_check
import thesis_incident
import thesis_ledgercore
import thesis_prisma
import thesis_style as S
import thesis_tables as T

AGENTS = {"prisma": thesis_prisma.build, "ledgercore": thesis_ledgercore.build,
          "incident": thesis_incident.build}


def main(argv):
    S.setup()
    T.write_macros()
    for name in argv or AGENTS:
        print(name)
        AGENTS[name]()
    if thesis_check.DIVERGENCES:
        print(f"\n{len(thesis_check.DIVERGENCES)} divergence(s) from the docs:")
        for d in thesis_check.DIVERGENCES:
            print("  -", d)


if __name__ == "__main__":
    main(sys.argv[1:])
