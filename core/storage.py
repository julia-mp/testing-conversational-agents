import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import ExecutionResult, EvaluationResult

def get_output_path(
    experiment_name: str,
    run_id: str,
    processed: bool = False,
) -> Path:
    output_dir = ROOT / "storage" / ("processed" if processed else "raw")
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{experiment_name}_{run_id}.jsonl"

def save_results(
    experiment_name: str,
    results: ExecutionResult | EvaluationResult,
    run_id: str,
    processed: bool = False,
) -> None:
    output_path = get_output_path(experiment_name, run_id, processed=processed)
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(results.model_dump_json())
        f.write("\n")

def load_processed_results(experiment_name: str) -> list[dict]:
    path = ROOT / "storage" / "processed" / f"{experiment_name}.jsonl"
    results = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            results.append(json.loads(line))
    return results

def find_latest_raw_path(experiment_name: str) -> Path | None:
    candidates = sorted(
        (ROOT / "storage" / "raw").glob(f"{experiment_name}_*.jsonl"),
        key=lambda p: p.stat().st_mtime,
    )
    return candidates[-1] if candidates else None

def derive_run_id_from_raw_path(experiment_name: str, raw_path: Path) -> str:
    """Derive the label that names this evaluation's processed output.

    The run_id exists to tie a processed file back to the generations it
    scored, so it is derived from the raw file's own name wherever that name
    carries the information:

    * `raw/f1_ledgercore_20260723_204524.jsonl` -> `20260723_204524`
      (the generation timestamp, so the raw/processed pair share a name)
    * `consolidated/f1_ledgercore.jsonl`        -> `consolidated`
      (a merge of several raw files has no timestamp of its own, so it is
      named for where it came from)
    * `elsewhere/my_merge.jsonl`                -> `my_merge`

    Pass --run-id to override, e.g. to keep two scoring passes over the same
    generations side by side.
    """
    prefix = f"{experiment_name}_"
    stem = raw_path.stem
    if stem.startswith(prefix) and stem[len(prefix):]:
        return stem[len(prefix):]
    if stem != experiment_name:
        return stem
    return raw_path.parent.name
