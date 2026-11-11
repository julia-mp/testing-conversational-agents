import argparse
from datetime import datetime
from pathlib import Path

from core.loaders import load_experiment_config, load_agent_version
from core.storage import get_output_path, find_latest_raw_path, derive_run_id_from_raw_path
from core.runner import run_generation_phase, run_evaluation_phase, VerdictDonor
from evaluators import EVALUATORS
from metrics.config import DEFAULT_CONFIG_PATH as METRICS_CONFIG_PATH, load_metrics_config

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
        "--experiment",
        default=None,
        help=(
            f"Evaluation only: experiment name declared in {METRICS_CONFIG_PATH.name}, "
            "used instead of --config. The entry supplies the agent and the raw "
            "file, so a frozen run can be re-scored without its generation config"
        ),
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

def resolve_from_metrics_entry(args) -> tuple[str, str, list[str], Path, str]:
    """Resolve the evaluation target from an `experiments/metrics.yaml` entry.

    The entry already declares the (agent, raw, processed) triple the metrics
    phase will read back, so scoring from it keeps both phases on one source of
    truth. The whole suite is loaded rather than a case subset: the raw rows
    decide what gets scored, so a case some generation config held back is
    still scored if the file contains it.
    """
    entry = load_metrics_config(args.experiment)
    raw_path = Path(args.raw_path) if args.raw_path else entry.raw
    run_id = args.run_id or derive_run_id_from_raw_path(entry.name, raw_path)

    # Scoring the declared pair must land on the declared processed path, or
    # the metrics phase would read a different (stale or absent) file 
    if not args.raw_path and not args.run_id:
        processed_path = get_output_path(entry.name, run_id, processed=True)
        if processed_path.resolve() != entry.processed.resolve():
            raise ValueError(
                f"Evaluating '{entry.name}' would write {processed_path}, but "
                f"{METRICS_CONFIG_PATH.name} declares processed: {entry.processed}. "
                "Fix the entry, or pass --run-id to name the output explicitly."
            )

    return entry.name, entry.agent, [], raw_path, run_id

def resolve_verdict_donor(args) -> VerdictDonor | None:
    """The experiment a metrics.yaml entry reuses verdicts from, if it names one."""
    if not args.experiment:
        return None
    donor_name = load_metrics_config(args.experiment).reuse_verdicts_from
    if donor_name is None:
        return None
    donor = load_metrics_config(donor_name)
    return VerdictDonor(donor.name, donor.raw, donor.processed, EVALUATORS)

def resolve_from_config(args) -> tuple[str, str, list[str], Path, str]:
    """Resolve the evaluation target from an experiment config yaml."""
    config = load_experiment_config(args.config or pick_config_interactively())
    agent_name = load_agent_version(config.versions[0]).agent

    if args.raw_path:
        raw_path = Path(args.raw_path)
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

    return config.name, agent_name, config.cases, raw_path, run_id

def main():
    args = parse_args()

    if args.config and args.experiment:
        raise ValueError(
            "--config and --experiment both name the experiment to score; pass one."
        )

    if args.mode in {"all", "generate"}:
        if args.experiment:
            raise ValueError(
                f"--experiment reads {METRICS_CONFIG_PATH.name}, which declares no "
                "versions or prompts; generation needs --config."
            )
        config = load_experiment_config(args.config or pick_config_interactively())
        versions = [load_agent_version(v) for v in config.versions]

        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        print(f"run_id={run_id}")
        raw_path = run_generation_phase(config, versions, run_id)
        print(f"[generate] raw_output={raw_path}")

        if args.mode == "all":
            processed_path = run_evaluation_phase(
                config.name,
                versions[0].agent,
                raw_path=raw_path,
                run_id=run_id,
                case_ids=config.cases,
                overwrite_processed=args.overwrite_processed,
            )
            print(f"[evaluate] processed_output={processed_path}")
        return

    experiment_name, agent_name, case_ids, raw_path, run_id = (
        resolve_from_metrics_entry(args) if args.experiment
        else resolve_from_config(args)
    )

    if not raw_path.exists():
        raise FileNotFoundError(f"Raw results file not found: {raw_path}")

    print(f"run_id={run_id}")
    print(f"[evaluate] experiment={experiment_name} agent={agent_name}")
    print(f"[evaluate] raw_input={raw_path}")
    processed_path = run_evaluation_phase(
        experiment_name,
        agent_name,
        raw_path=raw_path,
        run_id=run_id,
        case_ids=case_ids,
        overwrite_processed=args.overwrite_processed,
        donor=resolve_verdict_donor(args),
    )
    print(f"[evaluate] processed_output={processed_path}")

if __name__ == "__main__":
    main()
