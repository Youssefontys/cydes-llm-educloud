#!/bin/bash
# Vervolg van keten08 (2026-11-30): denken aan is gestopt na 5 proefruns, die alle 5 de limiet van 2048 tokens raakten
# zonder antwoord (elk ongeveer 9 minuten). De keuze en stap 5 lopen verder zoals in keten08.
cd /opt/cydes
D60="--dataset data/grfics-2026-11-27.json"
Q4="--models qwen3.5:4b-q4_K_M"; Q9="--models qwen3.5:9b-q4_K_M"
run() { echo "== $(date "+%d-%m %H:%M") $*"; venv/bin/python -m bench.run "$@"; }
best=$(venv/bin/python onderzoek/proeven/kies_beste.py results/2026-11-24-qwen3.5-4b-4cpu.jsonl results/2026-11-30-dev-examples.jsonl \
       results/2026-11-30-dev-think.jsonl results/2026-11-30-dev-examples-think.jsonl)
echo "== beste op de proef: $best"
case "$best" in
  examples) run $Q4 --variants direct --think off --examples $D60 --out results/2026-11-30-qwen3.5-4b-examples-60cases.jsonl
            run $Q9 --variants direct --think off --examples $D60 --out results/2026-11-30-qwen3.5-9b-examples-60cases.jsonl ;;
  *) echo "== niets verslaat de basis op de proef; geen extra meting op 60 cases" ;;
esac
echo "KETEN8-KLAAR $(date "+%d-%m %H:%M")"
