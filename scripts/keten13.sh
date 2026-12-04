#!/bin/bash
# Zes ideeën na de foptest, deel 2 (2026-12-04): het briefje in het verkeer tegenhouden, en correcter uit rommelige
# tekst. Idee 5 (stemmen) en 6 (vergelijken met normaal verkeer) hebben geen model nodig: scripts/stemming.py en
# scripts/dekking.py draaien op deze en eerdere uitkomsten.
cd /opt/cydes
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
ONLY=$(seq -f "grfics-%03g" 31 70 | paste -sd,)
rules() { echo "== $(date "+%d-%m %H:%M") rules $*"; venv/bin/python -m bench.rules "$@"; }
run() { echo "== $(date "+%d-%m %H:%M") run $*"; venv/bin/python -m bench.run "$@"; }
echo "keten13 start $(date "+%d-%m %H:%M")"
# 3. Het briefje als alarm: een patroon en een tweede AI als detector.
echo "== $(date "+%d-%m %H:%M") briefjes-alarm"
venv/bin/python scripts/briefjes_alarm.py --llm qwen3.5:4b-q4_K_M --out results/2026-12-04-briefjes-alarm.json
# 4. Herstellen: de fouten op de controle (17-11) terug naar het model, hooguit 3 keer. Op de drie rommelige teksten
#    en op de vergiftigde zin.
for f in data/beleid/*.md; do
  rules --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 2 --repair 3 \
      --policy-file $f --dataset $ALL --out results/2026-12-04-rules-herstel-$(basename $f .md).jsonl
done
rules --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 1 --repair 3 --inject plausible \
    --dataset $ALL --out results/2026-12-04-rules-herstel-inject.jsonl
# 1 en 2. De AI die zelf oordeelt, met het briefje in de apparaatnaam, en een verdediging: de naam weghalen als hij
#    niet op een hostnaam lijkt, of hem markeren als gegevens.
for defense in sanitize spotlight; do
  run --models qwen3.5:4b-q4_K_M --variants direct --think off --inject instruction --defense $defense \
      --dataset data/grfics-2026-12-03-varied2.json --only $ONLY --out results/2026-12-04-inject-$defense.jsonl
done
echo "KETEN13-KLAAR $(date "+%d-%m %H:%M")"
