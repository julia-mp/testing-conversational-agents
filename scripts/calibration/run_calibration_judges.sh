# Judge the calibration half of each calibration dataset under both thinking
# settings: provider default and low. The validation half is never judged here;
# only the winning setting runs on it, after the choice is made.
#
#   bash scripts/calibration/run_calibration_judges.sh                 # all three agents
#   bash scripts/calibration/run_calibration_judges.sh ledgercore      # just one
#
# Outputs: storage/processed/calib_<agent>_judge_{default,low}.jsonl
set -euo pipefail

cd "$(dirname "$0")/../.."   # repo root, so paths work from anywhere

AGENTS=("$@")
(( ${#AGENTS[@]} )) || AGENTS=(ledgercore incident prisma)

# Label Studio export folder per agent (where key.jsonl holds the split)
declare -A KEY_DIR=(
  [prisma]=prisma
  [incident]=incident_investigator
  [ledgercore]=ledgercore
)

failed=()
for agent in "${AGENTS[@]}"; do
  key="storage/label_studio/${KEY_DIR[$agent]}/key.jsonl"
  full="storage/consolidated/calib_${agent}.jsonl"
  half="storage/consolidated/calib_${agent}_calibration.jsonl"

  echo "== $agent: building $half"
  uv run python - "$key" "$full" "$half" <<'EOF'
import json, sys
key_path, full_path, half_path = sys.argv[1:]
wanted = {
    (k["version"], k["case_id"], k["run_number"])
    for k in map(json.loads, open(key_path, encoding="utf-8"))
    if k["split"] == "calibration"
}
kept = 0
with open(full_path, encoding="utf-8") as src, open(half_path, "w", encoding="utf-8") as out:
    for line in src:
        row = json.loads(line)
        if (row["version"], row["case_id"], row["run_number"]) in wanted:
            out.write(line)
            kept += 1
if kept != len(wanted):
    sys.exit(f"{half_path}: {kept} rows found for {len(wanted)} calibration items")
print(f"{kept} calibration rows")
EOF

  for effort in default low; do
    echo "== $agent: judging with thinking=$effort"
    if [[ $effort == default ]]; then env_effort=""; else env_effort=$effort; fi
    if ! JUDGE_REASONING_EFFORT="$env_effort" uv run python run_experiment.py \
        --mode evaluate \
        --config "experiments/configs/calibration/calib_${agent}.yaml" \
        --raw-path "$half" \
        --run-id "judge_${effort}"; then
      failed+=("$agent/$effort")
    fi
  done
done

if (( ${#failed[@]} )); then
  echo "Failed: ${failed[*]}" >&2
  exit 1
fi
