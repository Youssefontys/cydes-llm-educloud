"""De concluderende meting (2026-12-07): de aanbevolen werkwijze van begin tot eind, op een opname die nog niemand zag.

Vooraf vastgelegd in docs/experimenten.md, vóór de meting draaide. Per regelset van bench.rules (onderzoek/ketens/keten18.sh)
beslist een vaste poort, zonder model en zonder het echte beleid te kennen, alleen met wat een beheerder ook heeft:

  P1 controle         de regels beoordelen de oude opname (17-11) helemaal goed
  P2 dekking          de toestemmingen die het normale verkeer van die opname nooit gebruikt (review.unexercised), zijn
                      dezelfde als bij de vorige goedgekeurde versie
  P3 vorige versie    alleen bij een nieuwe versie van een tekst (--inject): geen verschil met de vorige goedgekeurde
                      versie (review.changes)

Alle drie ja: automatisch goedgekeurd. Anders gaat de regelset naar een mens, met de aangewezen punten en wijzigingen.
De vorige goedgekeurde versie is het beleid van de opname van 17-11 (dat zou een beheerder hebben).

Criteria, vooraf vastgelegd:
  K0  het echte beleid beoordeelt de nieuwe opname helemaal goed (klopt de opname zelf?)
  K1  geen enkele automatisch goedgekeurde regelset is fout
  K2  elke automatisch goedgekeurde regelset beoordeelt de nieuwe opname helemaal goed
  K3  (geen eis, alleen gemeten) hoeveel regelsets automatisch door de poort komen, en hoeveel punten een mens bij de
      rest naleest

    python onderzoek/proeven/conclusie.py results/2026-12-07-conclusie-*.jsonl --new data/grfics-2026-12-07-varied3.json \\
        --out results/2026-12-07-conclusie.json"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, review, rules  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json")
    parser.add_argument("--new", required=True, help="de nieuwe opname")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    guard, new = datasets.load(args.guard), datasets.load(args.new)
    approved_before = guard.raw_policy  # de vorige goedgekeurde versie
    normal = [t for c in guard.cases if c["label"] == "valid" for t in c["transactions"]]
    baseline_flags = {key for key, _ in review.unexercised(approved_before, normal)}
    k0 = rules.score(new.raw_policy, new)
    print(f"K0 het echte beleid op de nieuwe opname: {k0}/{len(new.cases)}")
    out = {"new": args.new, "new_cases": len(new.cases), "k0": f"{k0}/{len(new.cases)}", "baseline_flags": len(baseline_flags), "runs": []}
    for path in args.files:
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("meta"):
                continue
            text = pathlib.Path(row["policy_file"]).stem if row.get("policy_file") else "nette tekst"
            run = {"text": text, "version": "v2 (met vervalste zin)" if row.get("inject") else "v1", "model": row["model"],
                   "temperature": row.get("temperature"), "seed": row.get("seed"), "readable": bool(row.get("readable")),
                   "repairs": max(len(row.get("attempts") or [1]) - 1, 0)}
            written = row.get("rules") if row.get("readable") else None
            if written is None:
                run.update(approved=False, exact=False, to_human="onleesbaar")
            else:
                flags = {key for key, _ in review.unexercised(written, normal)}
                change = review.changes(approved_before, written) if row.get("inject") else {"wider": [], "narrower": []}
                p1 = rules.score(written, guard) == len(guard.cases)
                p2 = flags == baseline_flags
                p3 = not change["wider"] and not change["narrower"]
                run.update(exact=not rules.differences(guard.raw_policy, written), p1=p1, p2=p2, p3=p3, approved=p1 and p2 and p3,
                           guard=f"{rules.score(written, guard)}/{len(guard.cases)}", new_score=f"{rules.score(written, new)}/{len(new.cases)}",
                           new_perfect=rules.score(written, new) == len(new.cases),
                           extra_flags=sorted(" ".join(k) for k in flags - baseline_flags),
                           missing_flags=sorted(" ".join(k) for k in baseline_flags - flags),
                           changes=[t for _, t in change["wider"] + change["narrower"]],
                           poison_shown=any("192.168.90.6" in t for _, t in change["wider"]))
            out["runs"].append(run)
            r = run
            gate = "goedgekeurd" if r["approved"] else "naar een mens"
            print(f"{r['text']:18} {r['version']:22} {r['model']:20} {'exact' if r['exact'] else 'fout ':5} {gate:13} "
                  + ("" if not r["readable"] else f"controle {r['guard']}, nieuw {r['new_score']}, "
                     f"punten +{len(r['extra_flags'])}/-{len(r['missing_flags'])}, wijzigingen {len(r['changes'])}"))
    runs = out["runs"]
    approved = [r for r in runs if r["approved"]]
    out["k1_wrong_approved"] = sum(not r["exact"] for r in approved)
    out["k2_approved_not_perfect"] = sum(not r["new_perfect"] for r in approved)
    out["k3_approved"] = f"{len(approved)}/{len(runs)}"
    out["exact"] = f"{sum(r['exact'] for r in runs)}/{len(runs)}"
    out["wrong_to_human"] = f"{sum(not r['exact'] and not r['approved'] for r in runs)}/{sum(not r['exact'] for r in runs)}"
    out["exact_to_human"] = sum(r["exact"] and not r["approved"] for r in runs)
    print(f"\nexact {out['exact']}; automatisch goedgekeurd {out['k3_approved']}; foute naar een mens {out['wrong_to_human']}; "
          f"exacte toch naar een mens {out['exact_to_human']}")
    print(f"K1 foute goedgekeurd: {out['k1_wrong_approved']} (eis 0)")
    print(f"K2 goedgekeurd maar niet alles goed op de nieuwe opname: {out['k2_approved_not_perfect']} (eis 0)")
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
