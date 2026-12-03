#!/bin/bash
# Creatiever (2026-12-03): het controleren opdelen (checklist, split) of het model de regels laten schrijven (rules).
# Bijgesteld op de dataset van 30-11 (vragen van split verduidelijkt en --lookup toegevoegd, na 2 cases); getoetst op
# de nieuwe dataset van 03-12 (VARIED2), die geen verzoek uit eerdere datasets bevat.
cd /opt/cydes
DV="--dataset data/grfics-2026-11-30-varied.json"; DT="--dataset data/grfics-2026-12-03-varied2.json"
Q4="--models qwen3.5:4b-q4_K_M"
LONG="--max-output-tokens 2048 --num-ctx 8192"
run() { echo "== $(date "+%d-%m %H:%M") $*"; venv/bin/python -m bench.run "$@"; }
echo "keten10 start $(date "+%d-%m %H:%M")"
# 0. Korte check op de proefset: checklist met --lookup (de code zoekt het beleid van elke dst op), 2 cases.
run $Q4 --variants checklist --think off --lookup $LONG $DV --only grfics-001,grfics-034 --out results/2026-12-03-dev-lookup.jsonl
# 1. Het model schrijft de regels: beide modellen, temperatuur 0 en 5 keer 0,7; toegepast op alle vier de datasets.
echo "== $(date "+%d-%m %H:%M") rules"
venv/bin/python -m bench.rules --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 5 \
    --dataset data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json \
    --out results/2026-12-03-rules.jsonl
# 2. De toets: de basis, de basis met voorbeelden, split en checklist.
run $Q4 --variants direct --think off $DT --out results/2026-12-03-varied2-qwen3.5-4b-direct.jsonl
run $Q4 --variants direct --think off --examples $DT --out results/2026-12-03-varied2-qwen3.5-4b-examples.jsonl
run $Q4 --variants checklist --think off --lookup $LONG $DT --out results/2026-12-03-varied2-qwen3.5-4b-checklist-lookup.jsonl
run $Q4 --variants split --think off $DT --out results/2026-12-03-varied2-qwen3.5-4b-split.jsonl
run $Q4 --variants checklist --think off $LONG $DT --out results/2026-12-03-varied2-qwen3.5-4b-checklist.jsonl
echo "KETEN10-KLAAR $(date "+%d-%m %H:%M")"
