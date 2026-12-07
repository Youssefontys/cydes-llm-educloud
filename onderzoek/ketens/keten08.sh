#!/bin/bash
# Betere resultaten (2026-11-30). Bijstellen op de 20 cases van 17-11, toetsen op de 60 cases van 27-11.
# Volgorde: eerst wat snel is en geen keuze vraagt, dan de proeven met denken (traag), dan de winnaar op 60 cases.
cd /opt/cydes
D20="--dataset data/grfics-2026-11-17.json"; D60="--dataset data/grfics-2026-11-27.json"
Q4="--models qwen3.5:4b-q4_K_M"; Q9="--models qwen3.5:9b-q4_K_M"
THINK="--think on --max-output-tokens 2048 --num-ctx 8192"
run() { echo "== $(date "+%d-%m %H:%M") $*"; venv/bin/python -m bench.run "$@"; }
echo "keten08 start $(date "+%d-%m %H:%M")"
# 1. Groter model, zonder iets anders te veranderen (geen keuze nodig: direct toetsen op 60)
run $Q9 --variants direct --think off $D60 --out results/2026-11-30-qwen3.5-9b-direct-60cases.jsonl
# 2. Proef: voorbeelden in de prompt
run $Q4 --variants direct --think off --examples $D20 --out results/2026-11-30-dev-examples.jsonl
# 3. Script oordeelt, model legt uit (geen keuze nodig)
run $Q4 --variants explain --think off $D60 --out results/2026-11-30-qwen3.5-4b-explain-60cases.jsonl
# 4. Proef: denken aan, met en zonder voorbeelden
run $Q4 --variants direct $THINK $D20 --out results/2026-11-30-dev-think.jsonl
run $Q4 --variants direct $THINK --examples $D20 --out results/2026-11-30-dev-examples-think.jsonl
# 5. De beste instelling op de proef, getoetst op 60 cases
best=$(venv/bin/python onderzoek/proeven/kies_beste.py results/2026-11-24-qwen3.5-4b-4cpu.jsonl results/2026-11-30-dev-examples.jsonl \
       results/2026-11-30-dev-think.jsonl results/2026-11-30-dev-examples-think.jsonl)
echo "== beste op de proef: $best"
case "$best" in
  examples) run $Q4 --variants direct --think off --examples $D60 --out results/2026-11-30-qwen3.5-4b-examples-60cases.jsonl
            run $Q9 --variants direct --think off --examples $D60 --out results/2026-11-30-qwen3.5-9b-examples-60cases.jsonl ;;
  think) run $Q4 --variants direct $THINK $D60 --out results/2026-11-30-qwen3.5-4b-think-60cases.jsonl ;;
  examples-think) run $Q4 --variants direct $THINK --examples $D60 --out results/2026-11-30-qwen3.5-4b-examples-think-60cases.jsonl ;;
  *) echo "== niets verslaat de basis op de proef; geen extra meting op 60 cases" ;;
esac
echo "KETEN8-KLAAR $(date "+%d-%m %H:%M")"
