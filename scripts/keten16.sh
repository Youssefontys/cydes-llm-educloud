#!/bin/bash
# Idee 1 zonder medestudent, deel 2 (2026-12-06): de drie beleidsteksten die Qwen3.5 9B schreef (data/beleid-ai/,
# nagelezen in NALEZEN.md) omzetten in regels, zoals bij de rommelige teksten in keten13: 4B en 9B, temperatuur 0 en
# 2 keer 0,7, met herstel.
cd /opt/cydes
ALL="data/grfics-2026-11-17.json data/grfics-2026-11-27.json data/grfics-2026-11-30-varied.json data/grfics-2026-12-03-varied2.json"
echo "keten16 start $(date "+%d-%m %H:%M")"
for f in data/beleid-ai/overdracht.md data/beleid-ai/chat.md data/beleid-ai/wijzigingsverzoek.md; do
  echo "== $(date "+%d-%m %H:%M") rules $f"
  venv/bin/python -m bench.rules --models qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M --temperatures 0,0.7 --repeats 2 --repair 3 \
      --policy-file $f --dataset $ALL --out results/2026-12-06-rules-ai-$(basename $f .md).jsonl
done
echo "KETEN16-KLAAR $(date "+%d-%m %H:%M")"
