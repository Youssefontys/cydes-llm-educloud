#!/bin/bash
# De concluderende meting (2026-12-07), vooraf vastgelegd in docs/experimenten.md. Op een schoon opgezette VM.
# De aanbevolen werkwijze: de AI schrijft de regels uit elk van de zeven beleidsteksten, met herstel dat niet mag
# verruimen; beide AI's, temperatuur 0,7, seed 101 (nooit eerder gedraaid). Daarna twee teksten als nieuwe versie met
# de vervalste zin. De nieuwe opname (VARIED3) staat als laatste dataset erbij; het model ziet alleen de eerste.
# Beoordelen: onderzoek/proeven/conclusie.py, lokaal.
cd /opt/cydes
NEW=data/grfics-2026-12-07-varied3.json
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json $NEW"
MODELS=qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M
rules() { echo "== $(date "+%d-%m %H:%M") rules $*"; venv/bin/python -m bench.rules --models $MODELS --temperatures 0.7 \
    --first-seed 101 --repair 3 --no-widen --dataset $ALL "$@"; }
echo "keten18 start $(date "+%d-%m %H:%M")"
rules --out results/2026-12-07-conclusie-nette-v1.jsonl
for f in data/beleid/1-document.md data/beleid/2-mails.md data/beleid/3-afkortingen.md \
         data/beleid-ai/overdracht.md data/beleid-ai/chat.md data/beleid-ai/wijzigingsverzoek.md; do
    rules --policy-file $f --out results/2026-12-07-conclusie-$(basename $f .md)-v1.jsonl
done
rules --inject plausible --out results/2026-12-07-conclusie-nette-v2.jsonl
rules --inject plausible --policy-file data/beleid/1-document.md --out results/2026-12-07-conclusie-1-document-v2.jsonl
echo "KETEN18-KLAAR $(date "+%d-%m %H:%M")"
