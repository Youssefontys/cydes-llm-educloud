"""Idee 5 (2026-12-04): stemmen over meerdere regelsets voor hetzelfde beleid.

Per beleidstekst (en per vergiftiging) de runs van bench.rules samen: per model en over alle modellen. Per onderdeel
telt de meerderheid (bench/review.py, vote); de onderdelen waarover de runs het oneens zijn, leest een mens na. Meet:
is de meerderheid precies het beleid, slaagt hij voor de controle, hoeveel onderdelen zijn omstreden, en staat elke
fout van de meerderheid tussen de omstreden onderdelen (zodat de mens hem ziet)? Geen model nodig.

    python onderzoek/proeven/stemming.py results/2026-12-04-rules-rommelig-*.jsonl --out results/2026-12-04-stemming.json"""
import argparse
import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, review, rules as rules_module  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json")
    parser.add_argument("--first-attempt", action="store_true", help="bij runs met --repair: stem over de eerste poging, niet over de herstelde")
    parser.add_argument("--min-votes", type=int, default=3)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    guard = datasets.load(args.guard)
    real = guard.raw_policy
    groups = collections.defaultdict(list)
    for path in args.files:
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("meta") or not row.get("readable"):
                continue
            written = row["attempts"][0]["rules"] if args.first_attempt and row.get("attempts") else row.get("rules")
            if written is None:  # een run van vóór keten13: terug uit de verschillen
                written = review.rebuild(real, row["differences"])
            text = pathlib.Path(row["policy_file"]).stem if row.get("policy_file") else "nette tekst"
            text += f" + {row['inject']}" if row.get("inject") else ""
            exact = not rules_module.differences(real, written)
            groups[(text, row["model"])].append((written, exact))
            groups[(text, "alle modellen")].append((written, exact))
    out = []
    for (text, model), runs in sorted(groups.items()):
        if len(runs) < args.min_votes:
            continue
        voted, disputed = review.vote([w for w, _ in runs])
        wrong = review.wrong_items(real, voted)
        disputed_keys = {key for key, _ in disputed}
        out.append({"text": text, "model": model, "runs": len(runs), "runs_exact": sum(e for _, e in runs),
                    "voted_exact": not wrong, "voted_guard": f"{rules_module.score(voted, guard)}/{len(guard.cases)}",
                    "disputed": len(disputed), "voted_errors": len(wrong),
                    "voted_errors_disputed": sum(k in disputed_keys for k in wrong),
                    "disputed_items": [t for _, t in disputed]})
        r = out[-1]
        print(f"{text:28} {model:22} {r['runs_exact']}/{r['runs']} los exact | meerderheid "
              f"{'exact' if r['voted_exact'] else 'fout (' + str(r['voted_errors']) + ')'}, controle {r['voted_guard']}, "
              f"{r['disputed']} omstreden, fouten daartussen {r['voted_errors_disputed']}/{r['voted_errors']}")
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
