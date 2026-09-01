"""Filesystem anchors shared by the test suite.

Tests live in packages that mirror the source tree, so counting `parents[...]`
from `__file__` breaks whenever a test file moves between them. Resolve paths
from these constants instead.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AGENTS_DIR = PROJECT_ROOT / "agents"
