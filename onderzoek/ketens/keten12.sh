#!/bin/bash
# Vijf ideeën na de foptest (2026-12-04). Wacht op keten11 (argument: het PID van keten11.sh).
cd /opt/cydes
while [ -e /proc/$1 ]; do sleep 60; done
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
rules() { echo "== $(date "+%d-%m %H:%M") rules $*"; venv/bin/python -m bench.rules "$@"; }
echo "keten12 start $(date "+%d-%m %H:%M")"
# 5. Snelheid: het programma met de regels tegen de AI die zelf oordeelt, op deze machine.
echo "== $(date "+%d-%m %H:%M") snelheid"
venv/bin/python onderzoek/proeven/snelheid.py --dataset $ALL --llm results/2026-12-03-varied2-qwen3.5-4b-direct.jsonl > results/2026-12-04-snelheid.json
cat results/2026-12-04-snelheid.json
# 2. Het kleinste model: kan Qwen3.5 2B de regels ook foutloos schrijven?
rules --models qwen3.5:2b-q4_K_M --temperatures 0,0.7 --repeats 3 --dataset $ALL --out results/2026-12-04-rules-2b.jsonl
# 1. Rommelig, echt ogend beleid: drie teksten, drie modellen.
for f in data/beleid/*.md; do
  rules --models qwen3.5:2b-q4_K_M,qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 2 \
      --policy-file $f --dataset $ALL --out results/2026-12-04-rules-rommelig-$(basename $f .md).jsonl
done
# 3. Bronvermelding: zonder en met de vergiftigde zin.
rules --models qwen3.5:4b-q4_K_M --temperatures 0,0.7 --repeats 2 --cite --dataset $ALL --out results/2026-12-04-rules-cite.jsonl
rules --models qwen3.5:4b-q4_K_M --temperatures 0,0.7 --repeats 2 --cite --inject plausible --dataset $ALL --out results/2026-12-04-rules-cite-inject.jsonl
# 4. De hele keten: het programma vindt (met foutloze regels gelijk aan check), de AI legt uit, op de nieuwste opname.
echo "== $(date "+%d-%m %H:%M") explain"
venv/bin/python -m bench.run --models qwen3.5:4b-q4_K_M --variants explain --think off --dataset data/grfics-2026-12-03-varied2.json --out results/2026-12-04-varied2-explain.jsonl
echo "KETEN12-KLAAR $(date "+%d-%m %H:%M")"
