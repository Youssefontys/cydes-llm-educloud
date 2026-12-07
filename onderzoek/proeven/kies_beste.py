# Kiest de beste instelling voor direct uit de proef op de oude dataset (20 cases), voor de keten van 2026-11-30.
# De keuze gebeurt op de 20 cases van 17-11, zodat de 60 cases van 27-11 een eerlijke toets blijven.
# Regel: meeste juiste oordelen; bij gelijkspel minder CPU-seconden. Een instelling moet minstens MARGIN cases beter
# zijn dan de basis, anders blijft de basis. Drukt de naam van de winnaar af: plain, examples, think of
# examples-think. Alleen de standaardbibliotheek.
#
#     python onderzoek/proeven/kies_beste.py results/2026-11-24-qwen3.5-4b-4cpu.jsonl results/2026-11-30-dev-examples.jsonl ...
import json
import pathlib
import sys


def score(path, name):
    if not pathlib.Path(path).is_file():
        print(f"{name}: {path} bestaat niet, telt niet mee", file=sys.stderr)
        return None
    rows =[json.loads(line) for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if not r.get("meta") and r["variant"] == "direct" and r["model"] == "qwen3.5:4b-q4_K_M"]
    if len(rows) != 20:
        print(f"{name}: {len(rows)} van de 20 runs, telt niet mee", file=sys.stderr)
        return None
    correct, cpu = sum(r["correct"] for r in rows), sum(r["cpu_seconds"] or 0 for r in rows)
    print(f"{name}: {correct}/20 juist, {cpu:.0f} CPU-seconden", file=sys.stderr)
    return correct, -cpu


MARGIN = 2  # zoveel cases moet een instelling beter zijn dan de basis; één case op 20 is toeval


def main(paths):
    names = ["plain", "examples", "think", "examples-think"]
    scores = {n: score(p, n) for n, p in zip(names, paths)}
    best = max((n for n in scores if scores[n]), key=lambda n: scores[n])
    if scores["plain"] and best != "plain" and scores[best][0] < scores["plain"][0] + MARGIN:
        print(f"{best} is niet {MARGIN} cases beter dan de basis; de basis blijft", file=sys.stderr)
        best = "plain"
    print(best)


if __name__ == "__main__":
    main(sys.argv[1:])
