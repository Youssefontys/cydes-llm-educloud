# Hoe snel controleert het programma het verkeer met de regels, vergeleken met de AI die elk stukje zelf beoordeelt?
# Meet check() op alle transacties van de opgegeven datasets, een aantal keer achter elkaar, en zet daar de tijd per
# situatie van een meting met de AI naast (de mediaan van wall_seconds in een resultaatbestand).
#
#     python onderzoek/proeven/snelheid.py --dataset data/grfics-*.json --llm results/2026-12-03-varied2-qwen3.5-4b-direct.jsonl
#
# Drukt één regel JSON af. Alleen de standaardbibliotheek.
import argparse
import json
import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, grfics  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", nargs="+", required=True)
    parser.add_argument("--llm", help="een resultaatbestand van een meting met de AI, voor de vergelijking")
    parser.add_argument("--rounds", type=int, default=200)
    args = parser.parse_args(argv)
    sets = [datasets.load(path) for path in args.dataset]
    cases = [c for d in sets for c in d.cases]
    policy = sets[0].raw_policy
    transactions = sum(len(c["transactions"]) for c in cases)
    started = time.perf_counter()
    for _ in range(args.rounds):
        for c in cases:
            grfics.check(policy, c["transactions"])
    seconds = time.perf_counter() - started
    out = {"cases": len(cases), "transactions": transactions, "rounds": args.rounds,
           "program_seconds_per_case": seconds / (args.rounds * len(cases)),
           "program_transactions_per_second": round(args.rounds * transactions / seconds)}
    if args.llm:
        rows = [json.loads(line) for line in pathlib.Path(args.llm).read_text(encoding="utf-8").splitlines()[1:] if line.strip()]
        llm = statistics.median(r["wall_seconds"] for r in rows)
        out.update(llm_seconds_per_case=llm, times_faster=round(llm / out["program_seconds_per_case"]))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
