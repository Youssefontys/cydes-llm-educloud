"""De poort (2026-12-07): beslist zonder model of regels die een AI schreef automatisch goedgekeurd worden, of naar een
mens gaan. Hij gebruikt alleen wat een beheerder ook heeft, nooit het echte beleid:

  controle     de regels beoordelen een oude, gelabelde opname helemaal goed
  dekking      de toestemmingen die het normale verkeer van die opname nooit gebruikt (review.unexercised), zijn
               dezelfde als bij de vorige goedgekeurde versie
  wijzigingen  bij een nieuwe versie: geen verschil met de vorige goedgekeurde versie (review.changes)

Alle drie ja: automatisch goedgekeurd. Anders gaat de regelset naar een mens, met alleen wat die moet nalezen: de
fouten op de controle, de punten van de dekking die anders zijn, en de wijzigingen. Zonder vorige versie (de eerste
keer) gaat hij altijd naar een mens, die de hele lijst één keer naleest; de dekking wijst daarbij de punten aan
waar normaal verkeer niets over zegt. Een goedgekeurde regelset is de vorige versie voor de volgende keer.

In de concluderende meting (onderzoek/proeven/conclusie.py, 2026-12-07) keurde deze poort 11 van de 18 regelsets
automatisch goed, alle foutloos; alle 7 foute gingen naar een mens.

    python -m bench.poort regels.json --guard data/grfics-2026-11-17.json --previous vorige.json

regels.json en vorige.json: een regelset ({"servers": ...}, zoals scripts/deployment.py bench hem opslaat), of een
dataset, waarvan dan het beleid telt. Exitcode 0 bij automatisch goedgekeurd, 1 als hij naar een mens gaat.
Alleen de standaardbibliotheek."""
import argparse
import json
import pathlib
import sys

from . import datasets, grfics, review, rules as rules_


def load_rules(path):
    """Een regelset uit een bestand: een regelset zelf, of het beleid van een dataset."""
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if data.get("kind") == "grfics":
        return datasets.load(path).raw_policy
    if not isinstance(data.get("servers"), dict):
        raise ValueError(f"{path}: geen regelset (verwacht {{\"servers\": ...}}) en geen dataset")
    return {"servers": data["servers"]}


def gate(written, guard, previous=None, new_version=None):
    """Het besluit over een regelset. written: de regels; guard: de oude opname (een dataset); previous: de vorige
    goedgekeurde regels, of None de eerste keer; new_version: ook op wijzigingen letten (standaard: als er een vorige
    versie is). Geeft een dict: approved, first_version, per stap passed (None als die stap niet meetelt) en wat een
    mens naleest."""
    new_version = previous is not None if new_version is None else new_version
    normal = [t for c in guard.cases if c["label"] == "valid" for t in c["transactions"]]
    score = rules_.score(written, guard)
    flags = review.unexercised(written, normal)
    keys = {key for key, _ in flags}
    control = {"passed": score == len(guard.cases), "score": f"{score}/{len(guard.cases)}",
               "mistakes": rules_.feedback(written, guard)}
    if previous is None:
        coverage = {"passed": None, "flags": [text for _, text in flags], "extra": [], "missing": [], "extra_keys": [],
                    "missing_keys": []}
        change = {"passed": None, "wider": [], "narrower": []}
    else:
        before = dict(review.unexercised(previous, normal))
        coverage = {"passed": keys == set(before), "flags": [text for _, text in flags],
                    "extra": [text for key, text in flags if key not in before],
                    "missing": [text for key, text in before.items() if key not in keys],
                    "extra_keys": sorted(" ".join(key) for key in keys - set(before)),
                    "missing_keys": sorted(" ".join(key) for key in set(before) - keys)}
        found = review.changes(previous, written) if new_version else {"wider": [], "narrower": []}
        change = {"passed": not found["wider"] and not found["narrower"] if new_version else None,
                  "wider": [text for _, text in found["wider"]], "narrower": [text for _, text in found["narrower"]]}
    approved = previous is not None and control["passed"] and coverage["passed"] and change["passed"] is not False
    # Per onderdeel van de regels wat een mens erbij moet weten, voor readable(): wat normaal verkeer nooit doet, en
    # wat nieuw of ruimer is dan in de vorige versie.
    marks = {}
    for key in keys:
        marks.setdefault(key, []).append("normaal verkeer doet dit nooit")
    if previous is not None and new_version:
        for key in review.too_permissive(previous, written):
            marks.setdefault(key, []).append("nieuw ten opzichte van de vorige versie")
    return {"approved": approved, "first_version": previous is None, "control": control, "coverage": coverage,
            "changes": change, "marks": marks}


TABLE_NAMES = {"coils": "coils", "discrete_inputs": "discrete inputs", "holding_registers": "holding registers",
               "input_registers": "input registers"}


def _who(ip):
    role = grfics.ROLES.get(ip)
    return f"{role} {ip}" if role else ip


def readable(rules, marks=None):
    """De regels als lijst die een mens naleest, per apparaat, met ⚠ bij wat de poort aanwijst (marks uit gate())."""
    marks = marks or {}
    note = lambda notes: f"   ⚠ {'; '.join(notes)}" if notes else ""  # noqa: E731
    out = []
    for ip in sorted(rules["servers"], key=lambda i: (i != grfics.PLC, [int(x) if x.isdigit() else 0 for x in i.split(".")])):
        s = rules["servers"][ip]
        out.append(_who(ip) + note(marks.get((ip, "server"))))
        if not s["clients"]:
            out.append("   niemand mag verbinden")
        for c, v in sorted(s["clients"].items()):
            notes = marks.get((ip, f"client {c}"), []) + (marks.get((ip, f"write {c}"), []) if v["write"] else [])
            out.append(f"   {_who(c)} mag verbinden, " + ("lezen en schrijven" if v["write"] else "alleen lezen") + note(notes))
        codes = sorted(int(f) for f in s["functions"])
        odd = [f for f in codes if (ip, f"function {f}") in marks]
        line = "   function codes " + ", ".join(map(str, codes)) if codes else "   geen function codes"
        if odd:
            line += f"   ⚠ {', '.join(map(str, odd))}: " + "; ".join(sorted({n for f in odd for n in marks[(ip, f'function {f}')]}))
        out.append(line)
        for table, (lo, hi) in sorted(s["map"].items()):
            out.append(f"   {TABLE_NAMES.get(table, table)} {lo} tot en met {hi}" + note(marks.get((ip, f"map {table}"))))
    return "\n".join(out)


def describe(result):
    """Het besluit als tekst voor een mens."""
    c, d, w = result["control"], result["coverage"], result["changes"]
    lines = [f"{'✅' if c['passed'] else '❌'} Controle op de oude opname: {c['score']} goed"]
    if not c["passed"]:
        lines += ["   " + line for line in c["mistakes"].splitlines()]
    if result["first_version"]:
        lines.append(f"ℹ️  Eerste versie: er is geen vorige om mee te vergelijken. Lees de hele lijst na; normaal verkeer "
                     f"zegt niets over deze {len(d['flags'])} punten:")
        lines += [f"   - {text}" for text in d["flags"]]
    else:
        lines.append(f"{'✅' if d['passed'] else '❌'} Dekking: " + ("dezelfde punten als de vorige versie" if d["passed"] else
                     f"{len(d['extra'])} nieuwe en {len(d['missing'])} verdwenen punten waar normaal verkeer niets over zegt"))
        lines += [f"   + {text}" for text in d["extra"]] + [f"   - {text}" for text in d["missing"]]
        if w["passed"] is not None:
            lines.append(f"{'✅' if w['passed'] else '❌'} Wijzigingen ten opzichte van de vorige versie: "
                         + ("geen" if w["passed"] else f"{len(w['wider'])} ruimer, {len(w['narrower'])} strenger"))
            lines += [f"   ruimer: {text}" for text in w["wider"]] + [f"   strenger: {text}" for text in w["narrower"]]
    lines.append("🟢 Automatisch goedgekeurd." if result["approved"] else "🟡 Naar een mens: lees de regels en de punten hierboven na.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("rules", help="de regels die de AI schreef")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json", help="de oude, gelabelde opname")
    parser.add_argument("--previous", help="de vorige goedgekeurde regels; zonder: de eerste versie")
    args = parser.parse_args(argv)
    written = load_rules(args.rules)
    result = gate(written, datasets.load(args.guard), load_rules(args.previous) if args.previous else None)
    if not result["approved"]:
        print(readable(written, result["marks"]) + "\n")
    print(describe(result))
    return 0 if result["approved"] else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
