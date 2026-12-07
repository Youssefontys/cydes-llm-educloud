#!/bin/bash
# Idee 1 zonder medestudent (2026-12-06): Qwen3.5 9B schrijft het beleid in drie stijlen (onderzoek/proeven/beleid_schrijven.py).
# Start pas als keten14 klaar is, zodat de twee elkaar niet vertragen. Het omzetten van deze teksten in regels
# draait in een volgende keten, nadat we de teksten hebben nagelezen.
cd /opt/cydes
until grep -q KETEN14-KLAAR results/keten14.log; do sleep 60; done
echo "keten15 start $(date "+%d-%m %H:%M")"
venv/bin/python onderzoek/proeven/beleid_schrijven.py --out-dir data/beleid-ai
echo "KETEN15-KLAAR $(date "+%d-%m %H:%M")"
