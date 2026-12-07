#!/bin/bash
# De echte toets (2026-11-30): de gevarieerde dataset, met andere verzoeken per regel en het schrijfscenario.
# Wacht op keten08 en neemt de instelling over die daar op de proef won. Argument: het PID van keten08.sh.
cd /opt/cydes
while [ -e /proc/$1 ]; do sleep 60; done
DV="--dataset data/grfics-2026-11-30-varied.json"
Q4="--models qwen3.5:4b-q4_K_M"; Q9="--models qwen3.5:9b-q4_K_M"
THINK="--think on --max-output-tokens 2048 --num-ctx 8192"
run() { echo "== $(date "+%d-%m %H:%M") $*"; venv/bin/python -m bench.run "$@"; }
best=$(grep -o "beste op de proef: .*" results/keten08.log | tail -1 | cut -d" " -f5)
echo "keten09 start $(date "+%d-%m %H:%M"), winnaar uit keten08: ${best:-onbekend}"
run $Q4 --variants direct --think off $DV --out results/2026-11-30-varied-qwen3.5-4b-direct.jsonl
run $Q9 --variants direct --think off $DV --out results/2026-11-30-varied-qwen3.5-9b-direct.jsonl
run $Q4 --variants explain --think off $DV --out results/2026-11-30-varied-qwen3.5-4b-explain.jsonl
case "$best" in
  examples) run $Q4 --variants direct --think off --examples $DV --out results/2026-11-30-varied-qwen3.5-4b-examples.jsonl
            run $Q9 --variants direct --think off --examples $DV --out results/2026-11-30-varied-qwen3.5-9b-examples.jsonl ;;
  think) run $Q4 --variants direct $THINK $DV --out results/2026-11-30-varied-qwen3.5-4b-think.jsonl ;;
  examples-think) run $Q4 --variants direct $THINK --examples $DV --out results/2026-11-30-varied-qwen3.5-4b-examples-think.jsonl ;;
  *) echo "== geen instelling verslaat de basis; alleen de basis gemeten" ;;
esac
echo "KETEN9-KLAAR $(date "+%d-%m %H:%M")"
