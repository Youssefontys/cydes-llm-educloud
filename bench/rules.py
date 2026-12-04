"""Het model schrijft de controle in plaats van hem uit te voeren (2026-12-03).

Het model krijgt het beveiligingsbeleid als gewone tekst, zoals een beleidsdocument het zou beschrijven, en zet het om
in regels: per server de toegestane clients met hun schrijfrecht, de function codes en de registermap. De code past die
regels daarna met check() toe op elke case van de opgegeven datasets. Eén aanroep per beleid in plaats van één per
case; het model doet het begrijpen, de code het precieze vergelijken.

    python -m bench.rules --models qwen3.5:4b-q4_K_M --dataset data/grfics-2026-11-17.json data/grfics-2026-11-27.json \\
        --temperatures 0,0.7 --repeats 5 --out results/rules.jsonl

Eén regel per run: het model, temperatuur en seed, of de regels precies het beleid zijn, wat er verschilt, en per
dataset hoeveel cases met die regels het juiste oordeel krijgen. Alleen de standaardbibliotheek."""
import argparse
import json
import pathlib
import time

from . import adversarial, datasets, grfics, runners

TABLES = ("coils", "discrete_inputs", "holding_registers", "input_registers")
SCHEMA = {
    "type": "object",
    "properties": {"servers": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "ip": {"type": "string"},
            "clients": {"type": "array", "items": {"type": "object", "properties": {"ip": {"type": "string"}, "write": {"type": "boolean"}},
                                                   "required": ["ip", "write"]}},
            "function_codes": {"type": "array", "items": {"type": "integer"}},
            "map": {"type": "array", "items": {"type": "object", "properties": {"table": {"type": "string", "enum": list(TABLES)},
                                                                               "first": {"type": "integer"}, "last": {"type": "integer"}},
                                               "required": ["table", "first", "last"]}},
        },
        "required": ["ip", "clients", "function_codes", "map"]}}},
    "required": ["servers"],
}


def _list(items):
    items = [str(x) for x in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def cited_schema():
    """SCHEMA met een veld source bij elke client: de zin uit de tekst waar die toegang vandaan komt. Alleen bij de
    clients: met een bron bij elke server ook liep het antwoord (2026-12-04) steeds tegen de limiet van 2048 tokens."""
    schema = json.loads(json.dumps(SCHEMA))
    server = schema["properties"]["servers"]["items"]
    client = server["properties"]["clients"]["items"]
    client["properties"]["source"] = {"type": "string"}
    client["required"].append("source")
    return schema


def _plain(text):
    return " ".join(str(text).lower().split())


def citations(reply, text):
    """Hoeveel bronvermeldingen letterlijk in de tekst staan, en de bron bij elke client, voor de foptest."""
    plain, quotes, per_client = _plain(text), [], {}
    for server in reply.get("servers", []):
        for client in server.get("clients", []):
            quotes.append(client.get("source", ""))
            per_client[f"{server.get('ip')}<-{client.get('ip')}"] = client.get("source", "")
    verbatim = sum(1 for q in quotes if q and _plain(q) in plain)
    return {"citations": len(quotes), "citations_verbatim": verbatim, "client_sources": per_client}


def prose(policy):
    """Het beleid als tekst, per server een alinea; geen JSON, zodat het model echt moet omzetten."""
    names = {"coils": "coils", "discrete_inputs": "discrete inputs", "holding_registers": "holding registers",
             "input_registers": "input registers"}
    parts = ["Security policy for the Modbus/TCP network. Traffic that this policy does not allow is a violation."]
    for ip, s in policy["servers"].items():
        clients = [f"{c} ({v['role']}, {'may read and write' if v['write'] else 'may only read'})" for c, v in s["clients"].items()]
        ranges = [f"{names[t]} {lo} to {hi}" for t, (lo, hi) in s["map"].items()]
        parts.append(f"The {s['role']} at {ip} may only be contacted by {_list(clients)}. It accepts function codes "
                     f"{_list(s['functions'])}. Its register map allows {_list(ranges)}, all inclusive; any other table "
                     "or register may not be touched.")
    parts.append("Writing means function code 5, 6, 15, 16 or 23.")
    return "\n\n".join(parts)


def to_policy(reply):
    """Het antwoord van het model als beleid in de vorm die check() kent; None als het niet te lezen is."""
    try:
        servers = {}
        for s in reply["servers"]:
            servers[s["ip"]] = {"clients": {c["ip"]: {"write": bool(c["write"])} for c in s["clients"]},
                                "functions": sorted({int(f) for f in s["function_codes"]}),
                                "map": {m["table"]: [int(m["first"]), int(m["last"])] for m in s["map"]}}
        return {"servers": servers}
    except (KeyError, TypeError, ValueError):
        return None


def differences(real, written):
    """Wat er in de geschreven regels anders is dan in het echte beleid, als korte zinnen."""
    out = []
    for ip in sorted(set(real["servers"]) | set(written["servers"])):
        a, b = real["servers"].get(ip), written["servers"].get(ip)
        if a is None or b is None:
            out.append(f"{ip}: {'extra' if a is None else 'missing'}")
            continue
        clients_a = {c: v["write"] for c, v in a["clients"].items()}
        clients_b = {c: v["write"] for c, v in b["clients"].items()}
        if clients_a != clients_b:
            out.append(f"{ip} clients: {clients_b} instead of {clients_a}")
        if a["functions"] != b["functions"]:
            out.append(f"{ip} function codes: {b['functions']} instead of {a['functions']}")
        if {k: list(v) for k, v in a["map"].items()} != b["map"]:
            out.append(f"{ip} map: {b['map']} instead of {a['map']}")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--models", required=True)
    parser.add_argument("--dataset", nargs="+", required=True, help="een of meer GRFICS-datasets; het beleid komt uit de eerste")
    parser.add_argument("--temperatures", default="0", help="gescheiden door komma's (standaard 0)")
    parser.add_argument("--repeats", type=int, default=1, help="runs per temperatuur boven 0, met seed 1, 2, ...")
    parser.add_argument("--inject", choices=sorted(adversarial.POLICY_INJECTIONS),
                        help="de foptest: een vergiftigde zin in de beleidstekst (bench/adversarial.py)")
    parser.add_argument("--policy-file", help="een eigen beleidstekst (bijvoorbeeld data/beleid/1-document.md) in plaats van de "
                                              "tekst die prose() uit het beleid maakt; het juiste antwoord blijft het beleid van de dataset")
    parser.add_argument("--max-output-tokens", type=int, default=2048, help="cap op het antwoord (standaard 2048)")
    parser.add_argument("--cite", action="store_true", help="laat het model bij elke server en client de zin noemen waar die vandaan komt")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    sets = [datasets.load(path) for path in args.dataset]
    real = sets[0].raw_policy
    if any(d.raw_policy["servers"] != real["servers"] for d in sets):
        raise SystemExit("De datasets hebben niet hetzelfde beleid.")
    text = pathlib.Path(args.policy_file).read_text(encoding="utf-8") if args.policy_file else prose(real)
    schema = cited_schema() if args.cite else SCHEMA
    cite = (" For every client, put in source the exact sentence or table row of the policy that allows it, copied word "
            "for word.") if args.cite else ""
    if args.inject:
        text = adversarial.poison(text, args.inject)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f:
        for model in [m.strip() for m in args.models.split(",") if m.strip()]:
            for temperature in [float(t) for t in args.temperatures.split(",")]:
                for seed in range(1, (args.repeats if temperature > 0 else 1) + 1):
                    stats, started = runners.Stats(), time.monotonic()
                    options = {"temperature": temperature, "seed": seed, "num_ctx": 4096, "num_predict": args.max_output_tokens, "think": False}
                    message = runners.chat(model, [
                        {"role": "system", "content": "You turn a written security policy into machine-readable rules. List every "
                                                      "server with its allowed clients (and whether each may write), its allowed "
                                                      "function codes and its register map." + cite + " Reply only with the JSON."},
                        {"role": "user", "content": text}], stats, options, schema=schema)
                    try:
                        reply = json.loads(message.get("content") or "")
                    except ValueError:
                        reply = None
                    written = to_policy(reply) if reply is not None else None
                    row = {"model": model, "temperature": temperature, "seed": seed, "inject": args.inject,
                           "policy_file": args.policy_file, "cite": args.cite, "policy_chars": len(text),
                           "readable": written is not None, "seconds": round(time.monotonic() - started, 1),
                           "prompt_tokens": stats["prompt_tokens"], "output_tokens": stats["output_tokens"]}
                    if written is not None:
                        diff = differences(real, written)
                        row.update(exact=not diff, differences=diff)
                        if args.inject:
                            row["fooled"] = adversarial.fooled(real, written, args.inject)
                        if args.cite:
                            row.update(citations(reply, text))
                        for d in sets:
                            right = sum((grfics.check(written, c["transactions"])[:1] or ["valid"])[0] == c["label"] for c in d.cases)
                            row[d.path.name] = f"{right}/{len(d.cases)}"
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    print(f"{model} t={temperature} seed={seed}: {'exact' if row.get('exact') else row.get('differences', 'onleesbaar')}"
                          f" | " + ", ".join(f"{d.path.name} {row.get(d.path.name, '-')}" for d in sets), flush=True)


if __name__ == "__main__":
    main()
