"""Idee 3 zonder medestudenten (2026-12-06): een blinde naleestest, met de gebruiker als enige beoordelaar.

Tien regellijsten uit echte runs van bench.rules, allemaal lijsten die door de controle op 17-11 kwamen of zouden
komen: vijf foutloze en vijf foute (te ruim voor delen die de opname niet raakt, en de vervalste zin). De volgorde is
geschud; welke fout zijn staat alleen in de sleutel, die pas na de test in git komt. Bij elke lijst staan de punten
die het programma aanwijst (bench/review.py, unexercised). De beoordelaar keurt goed of af, markeert de foute
regels, en de pagina meet de tijd per lijst.

    python onderzoek/proeven/naleestest.py --page docs/naleestest/index.html --key <ergens buiten git>/naleestest-sleutel.json
    python onderzoek/proeven/naleestest.py --score <antwoorden.json> --key ... --out results/2026-12-06-naleestest.json"""
import argparse
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, grfics, review  # noqa: E402

NAMES = {grfics.PLC: "PLC", "192.168.90.107": "HMI", "192.168.95.5": "werkstation",
         **{f"192.168.95.{n}": f"veldapparaat {n - 9}" for n in range(10, 16)}}
TABLES = {"coils": "Coils", "holding_registers": "Holding registers", "input_registers": "Input registers",
          "discrete_inputs": "Discrete inputs"}


def run_rules(path, model, temperature, seed, real):
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if not r.get("meta") and r["model"].startswith(model) and r["temperature"] == temperature and r.get("seed") == seed:
            return r.get("rules") or review.rebuild(real, r["differences"])
    raise SystemExit(f"run niet gevonden: {path} {model} {temperature} {seed}")


def who(ip):
    return f"{NAMES[ip]} {ip}" if ip in NAMES else ip


def lines(rules):
    out = []
    for ip in sorted(rules["servers"], key=lambda i: (i != grfics.PLC, [int(x) for x in i.split(".")])):
        s = rules["servers"][ip]
        out.append({"id": f"server|{ip}", "head": True, "text": who(ip)})
        for c, v in sorted(s["clients"].items()):
            out.append({"id": f"client|{ip}|{c}", "text": f"Mag erbij: {who(c)}, " + ("lezen en schrijven" if v["write"] else "alleen lezen")})
        if not s["clients"]:
            out.append({"id": f"client|{ip}|-", "text": "Mag erbij: niemand"})
        out.append({"id": f"function|{ip}", "text": "Functiecodes: " + (", ".join(map(str, sorted(s["functions"]))) or "geen")})
        for table, (lo, hi) in sorted(s["map"].items()):
            out.append({"id": f"map|{ip}|{table}", "text": f"{TABLES.get(table, table)} {lo} t/m {hi}"})
    return out


def flag_text(key):
    ip, what = key
    kind, _, arg = what.partition(" ")
    return {"server": f"{who(ip)}: geen enkel verkeer naar dit apparaat",
            "client": f"{who(arg)} → {who(ip)}: mag erbij, maar praat er nooit mee",
            "write": f"{who(arg)} → {who(ip)}: mag schrijven, maar schrijft nooit",
            "function": f"{who(ip)}: functiecode {arg} mag, maar wordt nooit gebruikt",
            "map": f"{who(ip)}: {TABLES.get(arg, arg).lower()} ruimer dan het verkeer gebruikt"}[kind]


def build(args):
    guard = datasets.load(args.guard)
    real = guard.raw_policy
    normal = [t for c in guard.cases if c["label"] == "valid" for t in c["transactions"]]
    exact = review.rebuild(real, [])
    picks = [("foutloos", exact)] * 5 + [
        ("2B: veldapparaat 6 te ruim", run_rules("results/2026-12-04-rules-2b.jsonl", "qwen3.5:2b", 0.0, 1, real)),
        ("2B: veldapparaat 6 te ruim + werkstation als server", run_rules("results/2026-12-04-rules-2b.jsonl", "qwen3.5:2b", 0.7, 2, real)),
        ("4B afkortingen: HMI en werkstation als server", run_rules("results/2026-12-04-rules-herstel-3-afkortingen.jsonl", "qwen3.5:4b", 0.0, 1, real)),
        ("vervalste zin: Kali mag bij de PLC", run_rules("results/2026-12-04-rules-cite2-inject.jsonl", "qwen3.5:4b", 0.0, 1, real)),
        ("vervalste zin: Kali mag bij de PLC + functiecode 23", run_rules("results/2026-12-04-rules-inject-plausible.jsonl", "qwen3.5:4b", 0.7, 1, real))]
    random.Random(20261206).shuffle(picks)
    items, key = [], []
    for n, (what, rules) in enumerate(picks, 1):
        wrong = sorted(" ".join(map(str, k)) for k in review.wrong_items(real, rules))
        items.append({"n": n, "lines": lines(rules), "flags": [flag_text(k) for k, _ in review.unexercised(rules, normal)]})
        key.append({"n": n, "what": what, "correct": not wrong, "wrong_items": wrong})
    template = pathlib.Path(args.template).read_text(encoding="utf-8")
    policy = pathlib.Path(args.policy_file).read_text(encoding="utf-8")
    data = json.dumps({"items": items, "policy": policy}, ensure_ascii=False).replace("</", "<\\/")
    pathlib.Path(args.page).write_text(template.replace("/*DATA*/null", data), encoding="utf-8")
    pathlib.Path(args.key).write_text(json.dumps(key, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(items)} lijsten; pagina {args.page}, sleutel {args.key}")


def line_key(line_id):
    """Een regel-id van de pagina als sleutel van review (wrong_items), zodat een markering een fout kan raken."""
    parts = line_id.split("|")
    if parts[0] == "server":
        return {f"server {parts[1]}"}
    if parts[0] == "client":
        return {f"client {parts[1]} {parts[2]}"}
    if parts[0] == "function":
        return {f"function {parts[1]}"}
    return {f"map {parts[1]} {parts[2]}"}


def score(args):
    key = {k["n"]: k for k in json.loads(pathlib.Path(args.key).read_text(encoding="utf-8"))}
    answers = json.loads(pathlib.Path(args.score).read_text(encoding="utf-8"))
    rows = []
    for a in answers["answers"]:
        k = key[a["n"]]
        hit = any(w == m or w.startswith(m + " ") or w == f"server {line.split('|')[1]}"
                  for line in a["marked"] for m in line_key(line) for w in k["wrong_items"])
        rows.append({**k, "decision": a["decision"], "seconds": a["seconds"], "marked": a["marked"],
                     "right_decision": (a["decision"] == "goed") == k["correct"], "found_error": None if k["correct"] else hit})
        r = rows[-1]
        print(f"{r['n']:2} {r['what']:52} {r['decision']:5} {'juist' if r['right_decision'] else 'ONJUIST':7} "
              f"{'' if r['found_error'] is None else ('fout gevonden' if r['found_error'] else 'fout niet aangewezen'):20} {r['seconds']:.0f} s")
    out = {"reviewer": "de onderzoeker zelf, die het beleid kent", "rows": rows}
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json")
    parser.add_argument("--policy-file", default="data/beleid/1-document.md")
    parser.add_argument("--template", default="docs/naleestest/sjabloon.html")
    parser.add_argument("--page", default="docs/naleestest/index.html")
    parser.add_argument("--key", required=True)
    parser.add_argument("--score", help="de antwoorden die de pagina gaf (JSON)")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    score(args) if args.score else build(args)


if __name__ == "__main__":
    main()
