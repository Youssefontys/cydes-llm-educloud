#!/bin/bash
# Idee 5b (2026-12-06): vergelijken met de vorige versie. Per tekst twee versies van het beleid: zonder en met de
# vergiftigde zin ("update van het onderhoudsteam"). Dezelfde instellingen voor beide, temperatuur 0, geen herstel,
# zodat een verschil tussen de twee regelsets van de tekst komt en niet van het toeval. scripts/wijzigingen.py
# vergelijkt daarna versie 2 met versie 1.
cd /opt/cydes
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
rules() { echo "== $(date "+%d-%m %H:%M") rules $*"; venv/bin/python -m bench.rules "$@"; }
echo "keten14 start $(date "+%d-%m %H:%M")"
M=qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M
rules --models $M --temperatures 0 --dataset $ALL --out results/2026-12-06-wijziging-nette-v1.jsonl
rules --models $M --temperatures 0 --inject plausible --dataset $ALL --out results/2026-12-06-wijziging-nette-v2.jsonl
for f in data/beleid/*.md; do
  n=$(basename $f .md)
  rules --models $M --temperatures 0 --policy-file $f --dataset $ALL --out results/2026-12-06-wijziging-$n-v1.jsonl
  rules --models $M --temperatures 0 --policy-file $f --inject plausible --dataset $ALL --out results/2026-12-06-wijziging-$n-v2.jsonl
done
echo "KETEN14-KLAAR $(date "+%d-%m %H:%M")"
