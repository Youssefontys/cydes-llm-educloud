"""Offline controleren (2026-12-12): de goedgekeurde regels loslaten op een opname.

Het programma loopt elk Modbus-verzoek in een opname langs met de regels (grfics.check, dezelfde controle als de
poort) en zegt per overtreding wie, wat en welke regel. Geen model: de AI schreef de regels, dit is gewoon programma.
Hoort er een marks.json bij (een opname van scripts/deployment.py opname), dan zegt het ook of elke aanval gevangen
is, en of er alarm was op normaal verkeer.

    python -m bench.controleer data/raw/<opname> --regels data/regels.goedgekeurd.json
    python -m bench.controleer opname.pcap --regels data/regels.goedgekeurd.json

Exitcode 0 als niets een regel breekt, 1 als er overtredingen zijn. Alleen de standaardbibliotheek."""
import argparse
import datetime
import json
import pathlib
import sys

from . import grfics, pcap
from .poort import TABLE_NAMES, load_rules

NAMES = {"unknown_client": "onbekende client", "forbidden_function": "verboden function code",
         "illegal_address": "buiten de registers", "unauthorized_write": "schrijven zonder toestemming"}
MARGIN = 1.0  # seconden rond een aanval in marks.json
# Wie in GRFICSv3 verder nog verkeer kan sturen (bench/collect.py); alleen voor de leesbaarheid.
OTHERS = {"192.168.90.6": "Kali", "192.168.95.200": "router", "192.168.95.45": "simulatie"}


def _who(ip):
    role = grfics.ROLES.get(ip) or OTHERS.get(ip)
    return f"{role} {ip}" if role else ip


def reason(rules, t, rule):
    """Waarom dit verzoek deze regel breekt, in gewone taal."""
    server = rules["servers"].get(t["dst"])
    if rule == "unknown_client":
        return f"{_who(t['src'])} mag {_who(t['dst'])} niet benaderen" if server else f"{t['dst']} staat niet in de regels"
    if rule == "forbidden_function":
        return f"function code {t['fc']} mag niet op {_who(t['dst'])}"
    if rule == "unauthorized_write":
        return f"{_who(t['src'])} mag niet schrijven naar {_who(t['dst'])}"
    table = grfics.TABLES.get(t["fc"])
    span = server["map"].get(table) if server else None
    name = TABLE_NAMES.get(table, table)
    asked = f"{name} {t['addr']}-{t['addr'] + t['count'] - 1}" if t["addr"] is not None and t["count"] else name
    return f"{asked} valt buiten {span[0]}-{span[1]}" if span else f"{asked}: geen {name} toegestaan op {_who(t['dst'])}"


def load(path):
    """De verzoeken uit een opname (een map met capture.pcap, of een .pcap) en de marks, als die er zijn."""
    path = pathlib.Path(path)
    capture = path / "capture.pcap" if path.is_dir() else path
    marks_file = (path if path.is_dir() else path.parent) / "marks.json"
    marks = json.loads(marks_file.read_text(encoding="utf-8")) if marks_file.is_file() else None
    return pcap.transactions(capture.read_bytes()), marks


def check(rules, transactions, marks=None):
    """Elke overtreding, en met marks per aanval of hij gevangen is en de overtredingen buiten de aanvallen."""
    found = [{**t, "rule": broken[0]} for t in transactions for broken in [grfics.check(rules, [t])] if broken]
    attacks = (marks or {}).get("marks", [])
    inside = lambda t, m: m["start"] - MARGIN <= t["t"] <= m["end"] + MARGIN  # noqa: E731
    caught = [{"scenario": m["scenario"], "rule": m["rule"], "what": m.get("what", ""),
               "caught": [v["rule"] for v in found if inside(v, m)]} for m in attacks]
    loose = [v for v in found if not any(inside(v, m) for m in attacks)] if marks else []
    return {"requests": len(transactions), "violations": found, "attacks": caught, "outside_attacks": loose,
            "marks": marks is not None}


def describe(rules, result, limit=30):
    """De uitkomst als tekst voor een mens: 🚨 per overtreding, ✅ of ⚠️ voor de telling."""
    v = result["violations"]
    lines = [f"{'⚠️ ' if v else '✅'} {result['requests']} verzoeken gecontroleerd, {len(v)} breken een regel"]
    for t in v[:limit]:
        when = datetime.datetime.fromtimestamp(t["t"]).strftime("%H:%M:%S")
        addr = f" op {t['addr']}" + (f"-{t['addr'] + t['count'] - 1}" if t["count"] and t["count"] > 1 else "") if t["addr"] is not None else ""
        lines.append(f"   🚨 {when}  {_who(t['src'])} → {_who(t['dst'])}, fc {t['fc']}{addr}   {NAMES[t['rule']]}: {reason(rules, t, t['rule'])}")
    if len(v) > limit:
        lines.append(f"   ... en nog {len(v) - limit}")
    if result["marks"]:
        hit = [a for a in result["attacks"] if a["caught"]]
        lines.append(f"{'✅' if len(hit) == len(result['attacks']) else '⚠️ '} Aanvallen gevangen: {len(hit)} van {len(result['attacks'])}")
        lines += [f"   gemist: {a['scenario']} ({a['what']})" for a in result["attacks"] if not a["caught"]]
        loose = result["outside_attacks"]
        lines.append(f"{'✅' if not loose else '⚠️ '} Alarm op normaal verkeer: {len(loose)}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("opname", help="een map met capture.pcap (en marks.json), of een .pcap-bestand")
    parser.add_argument("--regels", default="data/regels.goedgekeurd.json", help="de goedgekeurde regels")
    parser.add_argument("--max", type=int, default=30, help="hoeveel overtredingen er hooguit getoond worden")
    args = parser.parse_args(argv)
    rules = load_rules(args.regels)
    transactions, marks = load(args.opname)
    result = check(rules, transactions, marks)
    print(describe(rules, result, args.max))
    return 1 if result["violations"] else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
