"""Idee 6 (2026-12-04): wijst een vergelijking met normaal verkeer de te ruime regels aan die de controle mist?

Voor elke run van bench.rules: welke onderdelen staan de regels toe zonder dat ze in het normale verkeer van de
controle (de geldige cases van de eerste dataset) voorkomen (bench/review.py, unexercised)? En staat elk onderdeel
waarin de regels te ruim zijn in die lijst? Geen model nodig; draait op alle bestaande runs.

    python scripts/dekking.py results/2026-12-0*-rules*.jsonl --out results/2026-12-04-dekking.json"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bench import datasets, review  # noqa: E402


def rows(paths):
    for path in paths:
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not row.get("meta") and row.get("readable"):
                yield pathlib.Path(path).name, row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json", help="de controle; zijn geldige cases zijn het normale verkeer")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    guard = datasets.load(args.guard)
    real, normal = guard.raw_policy, [t for c in guard.cases if c["label"] == "valid" for t in c["transactions"]]
    baseline = [text for _, text in review.unexercised(real, normal)]
    out = {"normal_transactions": len(normal), "flags_on_real_policy": baseline, "runs": []}
    for name, row in rows(args.files):
        rules = row.get("rules") or review.rebuild(real, row["differences"])
        flags = review.unexercised(rules, normal)
        loose = sorted(review.too_permissive(real, rules))
        passed = row.get(guard.path.name) == f"{len(guard.cases)}/{len(guard.cases)}"
        out["runs"].append({"file": name, "model": row["model"], "temperature": row["temperature"], "seed": row["seed"],
                            "exact": row["exact"], "passed_guard": passed, "flags": len(flags),
                            "too_permissive": [" ".join(p) for p in loose],
                            "too_permissive_flagged": sum(review.covered(flags, p) for p in loose)})
    runs = out["runs"]
    missed = [r for r in runs if r["passed_guard"] and not r["exact"]]
    out["summary"] = {
        "runs": len(runs), "exact": sum(r["exact"] for r in runs), "wrong_but_passed_guard": len(missed),
        "of_which_every_too_permissive_part_flagged": sum(r["too_permissive_flagged"] == len(r["too_permissive"]) and r["too_permissive"] != [] for r in missed),
        "of_which_without_too_permissive_part": sum(not r["too_permissive"] for r in missed),
        "too_permissive_parts_flagged": f"{sum(r['too_permissive_flagged'] for r in runs)}/{sum(len(r['too_permissive']) for r in runs)}",
        "flags_on_real_policy": len(baseline),
        "flags_on_wrong_but_passed": [r["flags"] for r in missed]}
    print(json.dumps(out["summary"], indent=1))
    for r in missed:
        print(f"  {r['file']} {r['model']} t={r['temperature']} s={r['seed']}: te ruim {r['too_permissive']}, "
              f"aangewezen {r['too_permissive_flagged']}, {r['flags']} vlaggen")
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
