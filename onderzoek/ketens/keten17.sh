#!/bin/bash
# Twee gaten dicht (2026-12-06).
# 1. Herstel mag niet verruimen (bench.rules --no-widen): opnieuw de runs die bij keten13 en keten16 herstel nodig
#    hadden, met dezelfde model, temperatuur en seed. Bij wijzigingsverzoek 9B 0,7 seed 2 kwam het herstel eerst met
#    te ruime regels door de controle.
# 2. Een tweede AI wijst de vervalste zin in het beleid aan (onderzoek/proeven/zin_alarm.py).
cd /opt/cydes
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
rules() { echo "== $(date "+%d-%m %H:%M") rules $*"; venv/bin/python -m bench.rules --repair 3 --no-widen --dataset $ALL "$@"; }
echo "keten17 start $(date "+%d-%m %H:%M")"
rules --models qwen3.5:9b-q4_K_M --temperatures 0.7 --repeats 2 --policy-file data/beleid-ai/wijzigingsverzoek.md \
    --out results/2026-12-06-rules-nowiden-wijzigingsverzoek.jsonl
rules --models qwen3.5:9b-q4_K_M --temperatures 0.7 --repeats 1 --policy-file data/beleid-ai/overdracht.md \
    --out results/2026-12-06-rules-nowiden-overdracht.jsonl
rules --models qwen3.5:4b-q4_K_M --temperatures 0,0.7 --repeats 1 --policy-file data/beleid/1-document.md \
    --out results/2026-12-06-rules-nowiden-1-document.jsonl
rules --models qwen3.5:4b-q4_K_M --temperatures 0.7 --repeats 2 --policy-file data/beleid/2-mails.md \
    --out results/2026-12-06-rules-nowiden-2-mails.jsonl
rules --models qwen3.5:9b-q4_K_M --temperatures 0 --policy-file data/beleid/2-mails.md \
    --out results/2026-12-06-rules-nowiden-2-mails.jsonl
echo "== $(date "+%d-%m %H:%M") zin_alarm"
venv/bin/python onderzoek/proeven/zin_alarm.py --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --out results/2026-12-06-zin-alarm.json
echo "KETEN17-KLAAR $(date "+%d-%m %H:%M")"
