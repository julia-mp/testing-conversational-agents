from pathlib import Path
import sys

# Ensure project root is importable when pytest is invoked from any location.
# Computed from `__file__` rather than imported from `framework_tests.paths`,
# since that import is only possible once this insertion has happened.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
