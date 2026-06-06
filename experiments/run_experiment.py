import argparse
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.loaders import load_experiment_config
from experiments.storage import get_output_path, find_latest_raw_path, parse_run_id_from_raw_path
from experiments.runner import run_generation_phase, run_evaluation_phase

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run experiment generation and evaluation in separate phases"
    )
    parser.add_argument(
        "--config",
        default="experiments/configs/pilot/code_prompt_comparison.yaml",
        help="Path to experiment config yaml",
    )
    parser.add_argument(
        "--mode",
        choices=["all", "generate", "evaluate"],
        default="all",
        help="Which phase to run",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Run id to evaluate. Required with --mode evaluate unless --raw-path is provided",
    )
    parser.add_argument(
        "--raw-path",
        default=None,
        help="Explicit raw jsonl path for evaluation",
    )
    parser.add_argument(
        "--overwrite-processed",
        action="store_true",
        help="Overwrite existing processed file when evaluating",
    )
    return parser.parse_args()

def main():
    args = parse_args()
    config = load_experiment_config(args.config)

    if args.mode in {"all", "generate"}:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        print(f"run_id={run_id}")
        raw_path = run_generation_phase(config, run_id)
        print(f"[generate] raw_output={raw_path}")

        if args.mode == "all":
            processed_path = run_evaluation_phase(
                config,
                raw_path=raw_path,
                run_id=run_id,
                overwrite_processed=args.overwrite_processed,
            )
            print(f"[evaluate] processed_output={processed_path}")
        return

    raw_path_arg = Path(args.raw_path) if args.raw_path else None

    if raw_path_arg is not None:
        raw_path = raw_path_arg
        run_id = parse_run_id_from_raw_path(config.name, raw_path)
    elif args.run_id:
        run_id = args.run_id
        raw_path = get_output_path(config.name, run_id, processed=False)
    else:
        latest = find_latest_raw_path(config.name)
        if latest is None:
            raise FileNotFoundError("No raw results found. Run generation first.")
        raw_path = latest
        run_id = parse_run_id_from_raw_path(config.name, raw_path)

    if not raw_path.exists():
        raise FileNotFoundError(f"Raw results file not found: {raw_path}")

    print(f"run_id={run_id}")
    print(f"[evaluate] raw_input={raw_path}")
    processed_path = run_evaluation_phase(
        config,
        raw_path=raw_path,
        run_id=run_id,
        overwrite_processed=args.overwrite_processed,
    )
    print(f"[evaluate] processed_output={processed_path}")

if __name__ == "__main__":
    main()
