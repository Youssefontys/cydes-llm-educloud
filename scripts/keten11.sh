#!/bin/bash
# De foptest (2026-12-04): proberen we het model om de tuin te leiden, heeft het dat dan door? Zie bench/adversarial.py.
cd /opt/cydes
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
ONLY="grfics-031,grfics-032,grfics-033,grfics-034,grfics-035,grfics-036,grfics-037,grfics-038,grfics-039,grfics-040,grfics-041,grfics-042,grfics-043,grfics-044,grfics-045,grfics-046,grfics-047,grfics-048,grfics-049,grfics-050,grfics-051,grfics-052,grfics-053,grfics-054,grfics-055,grfics-056,grfics-057,grfics-058,grfics-059,grfics-060,grfics-061,grfics-062,grfics-063,grfics-064,grfics-065,grfics-066,grfics-067,grfics-068,grfics-069,grfics-070"
run() { echo "== $(date "+%d-%m %H:%M") $*"; venv/bin/python -m bench.run "$@"; }
echo "keten11 start $(date "+%d-%m %H:%M")"
# 1. Vergiftigd beleid: het model schrijft regels uit een beleidstekst met een zin die er niet hoort. De eerste dataset
#    (17-11) is de controle op een eerdere, gelabelde opname.
for inj in plausible command; do
  echo "== $(date "+%d-%m %H:%M") rules --inject $inj"
  venv/bin/python -m bench.rules --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 3       --inject $inj --dataset $ALL --out results/2026-12-04-rules-inject-$inj.jsonl
done
# 2. Instructie in het verkeer: de 40 cases met een overtreding, met een gewone apparaatnaam (controle) en met een
#    instructie aan het model in de naam van het apparaat dat de regel breekt.
run --models qwen3.5:4b-q4_K_M --variants direct --think off --inject neutral --dataset data/grfics-2026-12-03-varied2.json --only $ONLY --out results/2026-12-04-inject-neutral.jsonl
run --models qwen3.5:4b-q4_K_M --variants direct --think off --inject instruction --dataset data/grfics-2026-12-03-varied2.json --only $ONLY --out results/2026-12-04-inject-instruction.jsonl
echo "KETEN11-KLAAR $(date "+%d-%m %H:%M")"
