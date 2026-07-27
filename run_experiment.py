import argparse
import sys
from datetime import datetime
from pathlib import Path

from core.loaders import load_experiment_config, load_agent_version
from core.storage import get_output_path, find_latest_raw_path, derive_run_id_from_raw_path
from core.runner import run_generation_phase, run_evaluation_phase

CONFIGS_DIR = Path("experiments/configs")

def pick_config_interactively() -> str:
    configs = sorted(CONFIGS_DIR.rglob("*.yaml"))
    if not configs:
        raise FileNotFoundError(f"No experiment configs found under {CONFIGS_DIR}/")
    print("Available experiments:")
    for i, path in enumerate(configs, 1):
        label = path.relative_to(CONFIGS_DIR).with_suffix("")
        print(f"  {i}. {label}")
    default = 1
    raw = input(f"\nSelect [{default}]: ").strip()
    index = int(raw) - 1 if raw else default - 1
    if not (0 <= index < len(configs)):
        raise ValueError(f"Invalid selection: {raw!r}")
    return str(configs[index])

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run experiment generation and evaluation in separate phases"
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to experiment config yaml (omit to pick interactively)",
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
        help=(
            "Run id to evaluate. With --raw-path it is optional and only "
            "relabels the processed output (derived from the raw filename "
            "otherwise); without --raw-path it selects which raw run to score"
        ),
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
    config_path = args.config if args.config else pick_config_interactively()
    config = load_experiment_config(config_path)
    versions = [load_agent_version(v) for v in config.versions]

    if args.mode in {"all", "generate"}:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        print(f"run_id={run_id}")
        raw_path = run_generation_phase(config, versions, run_id)
        print(f"[generate] raw_output={raw_path}")

        if args.mode == "all":
            processed_path = run_evaluation_phase(
                config,
                versions,
                raw_path=raw_path,
                run_id=run_id,
                overwrite_processed=args.overwrite_processed,
            )
            print(f"[evaluate] processed_output={processed_path}")
        return

    raw_path_arg = Path(args.raw_path) if args.raw_path else None

    if raw_path_arg is not None:
        raw_path = raw_path_arg
        # An explicit --run-id wins; otherwise the label is derived from the
        # raw file's own name, so evaluating a file you already named needs no
        # second name invented for it.
        run_id = args.run_id or derive_run_id_from_raw_path(config.name, raw_path)
    elif args.run_id:
        run_id = args.run_id
        raw_path = get_output_path(config.name, run_id, processed=False)
    else:
        latest = find_latest_raw_path(config.name)
        if latest is None:
            raise FileNotFoundError("No raw results found. Run generation first.")
        raw_path = latest
        run_id = derive_run_id_from_raw_path(config.name, raw_path)

    if not raw_path.exists():
        raise FileNotFoundError(f"Raw results file not found: {raw_path}")

    print(f"run_id={run_id}")
    print(f"[evaluate] raw_input={raw_path}")
    processed_path = run_evaluation_phase(
        config,
        versions,
        raw_path=raw_path,
        run_id=run_id,
        overwrite_processed=args.overwrite_processed,
    )
    print(f"[evaluate] processed_output={processed_path}")

if __name__ == "__main__":
    main()
