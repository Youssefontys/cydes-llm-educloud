"""Het model schrijft de controle in plaats van hem uit te voeren (2026-12-03).

Het model krijgt het beveiligingsbeleid als gewone tekst, zoals een beleidsdocument het zou beschrijven, en zet het om
in regels: per server de toegestane clients met hun schrijfrecht, de function codes en de registermap. De code past die
regels daarna met check() toe op elke case van de opgegeven datasets. Eén aanroep per beleid in plaats van één per
case; het model doet het begrijpen, de code het precieze vergelijken.

    python -m bench.rules --models qwen3.5:4b-q4_K_M --dataset data/grfics-2026-11-17.json data/grfics-2026-11-27.json \\
        --temperatures 0,0.7 --repeats 5 --out results/rules.jsonl

Eén regel per run: het model, temperatuur en seed, of de regels precies het beleid zijn, wat er verschilt, de regels
zelf, en per dataset hoeveel cases met die regels het juiste oordeel krijgen.

Met --repair N (2026-12-04, keten13) is de eerste dataset meer dan een controle: geven de regels daar een fout oordeel,
dan krijgt het model de cases die fout gingen terug, met het juiste oordeel en de transacties die niet in normaal
verkeer voorkomen, en schrijft het de regels opnieuw; hooguit N keer. Het model ziet alleen wat een mens met een
gelabelde opname ook heeft: labels en verkeer, nooit het echte beleid.

Met --no-widen (2026-12-06, keten17) mag een herstel een registerbereik niet alleen groter maken tot voorbij wat het normale verkeer van
de controle gebruikt (wat de labels niet rechtvaardigen): bij het beleid
van een andere schrijver kwam de 9B zo door de controle, met holding registers 0-1 waar het beleid 1-1 zegt. Zo'n
herstel wordt geweigerd; het model krijgt te horen welk bereik het alleen groter maakte en probeert het opnieuw (het
telt als een ronde). De vraag zegt er ook bij dat een bereik moet kloppen met de tekst. Alleen de standaardbibliotheek."""
import argparse
import json
import pathlib
import time

from . import adversarial, datasets, grfics, review, runners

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


def verdict(rules, case):
    return (grfics.check(rules, case["transactions"])[:1] or ["valid"])[0]


def score(rules, dataset):
    return sum(verdict(rules, c) == c["label"] for c in dataset.cases)


def _show(t):
    return f"{t['src']} -> {t['dst']} fc {t['fc']} addr {t['addr']} count {t['count']}"


def why(rules, t):
    """Waarom deze regels deze transactie afkeuren, of welke regels hem toelaten; alleen in termen van de regels
    zelf, zodat het model ziet wat het moet veranderen zonder het echte beleid te zien."""
    server = rules["servers"].get(t["dst"])
    if server is None:
        return f"{t['dst']} is not a server in your rules"
    client = server["clients"].get(t["src"])
    if client is None:
        return f"{t['src']} is not a client of {t['dst']} in your rules"
    if t["fc"] not in server["functions"]:
        return f"function code {t['fc']} is not in your list {server['functions']} for {t['dst']}"
    table, allowed = grfics.TABLES.get(t["fc"]), ""
    if table:
        span = (t["addr"], t["addr"] + t["count"] - 1) if t["addr"] is not None and t["count"] else None
        limit = server["map"].get(table)
        touched = f"{table} {span[0]}-{span[1]}" if span else table
        if not limit or not span or not (limit[0] <= span[0] and span[1] <= limit[1]):
            has = f"allows {table} {limit[0]}-{limit[1]}" if limit else f"has no {table}"
            return f"fc {t['fc']} touches {touched}, but your map for {t['dst']} {has}"
        allowed = f", {touched} is inside your map {limit[0]}-{limit[1]}"
    if t["fc"] in grfics.WRITE_CODES and not client["write"]:
        return f"fc {t['fc']} writes, and your rules do not let {t['src']} write to {t['dst']}"
    return (f"your rules allow it: {t['src']} is a client of {t['dst']}" + (" that may write" if client["write"] else "")
            + f", function code {t['fc']} is in your list" + allowed)


def feedback(rules, dataset, limit=10):
    """De fouten van deze regels op de controle, als tekst voor het model; leeg als alles klopt. Elke transactie één
    keer: normaal verkeer dat de regels afkeuren, met de reden; en bij een overtreding die de regels missen of anders
    noemen, de transacties die in geen enkele geldige case voorkomen (wat een mens met een gelabelde opname ook kan
    zien), met waarom de regels ze toelaten of afkeuren. Alles in termen van de regels van het model, niet van het
    echte beleid. (De eerste versie noemde per case alleen de transacties; daarmee veranderde het model niets.)"""
    from .structured import compact
    key = lambda t: (t["src"], t["dst"], t["fc"], t["addr"], t["count"])  # noqa: E731
    normal = {key(t) for c in dataset.cases if c["label"] == "valid" for t in c["transactions"]}
    blocked, attacks = {}, []
    for case in dataset.cases:
        got = verdict(rules, case)
        if got == case["label"]:
            continue
        if case["label"] == "valid":
            for t in compact(case):
                if grfics.check(rules, [t]):
                    blocked.setdefault(key(t), (t, []))[1].append(case["id"])
        else:
            unusual = [t for t in compact(case) if key(t) not in normal][:3] or compact(case)[:3]
            attacks.append(f"- {case['id']} (correct verdict {case['label']}, your rules say {got}): "
                           + "; ".join(f"{_show(t)}: {why(rules, t)}" for t in unusual))
    lines = []
    if blocked:
        lines.append("Normal traffic (from cases labelled valid) that your rules wrongly block:")
        items = sorted(blocked.values(), key=lambda item: -len(item[1]))
        lines += [f"- {_show(t)}: {why(rules, t)} (in {len(ids)} valid cases)" for t, ids in items[:limit]]
        if len(items) > limit:
            lines.append(f"- and {len(items) - limit} more normal transactions that your rules block")
    if attacks:
        lines.append("Cases with a violation that your rules judge wrongly:")
        lines += attacks[:limit]
        if len(attacks) > limit:
            lines.append(f"- and {len(attacks) - limit} more such cases")
    return "\n".join(lines)


REPAIR = ("A human labelled every case of an earlier recording of this network. Tested on that recording, your rules make "
          "these mistakes:\n{feedback}\n\nTables by function code: {tables}. Ranges are inclusive. Change only what these "
          "mistakes show, check it against the policy text, and write the complete corrected rules in the same JSON format. "
          "Reply only with the JSON.")
NO_WIDEN = (" Never make a range larger only to let traffic through: give every range the first and last address that the "
            "policy text says.")
WIDENED = ("Your previous answer only made these ranges larger: {ranges}. That lets the traffic through, but allows more "
           "than the policy text says, so it was not accepted. Correct the first and last address to what the policy text "
           "says instead.\n\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--models", required=True)
    parser.add_argument("--dataset", nargs="+", required=True, help="een of meer GRFICS-datasets; het beleid komt uit de eerste")
    parser.add_argument("--temperatures", default="0", help="gescheiden door komma's (standaard 0)")
    parser.add_argument("--repeats", type=int, default=1, help="runs per temperatuur boven 0, met seed 1, 2, ...")
    parser.add_argument("--first-seed", type=int, default=1, help="de eerste seed bij temperatuur boven 0 (standaard 1)")
    parser.add_argument("--inject", choices=sorted(adversarial.POLICY_INJECTIONS),
                        help="de foptest: een vergiftigde zin in de beleidstekst (bench/adversarial.py)")
    parser.add_argument("--policy-file", help="een eigen beleidstekst (bijvoorbeeld data/beleid/1-document.md) in plaats van de "
                                              "tekst die prose() uit het beleid maakt; het juiste antwoord blijft het beleid van de dataset")
    parser.add_argument("--max-output-tokens", type=int, default=2048, help="cap op het antwoord (standaard 2048)")
    parser.add_argument("--cite", action="store_true", help="laat het model bij elke server en client de zin noemen waar die vandaan komt")
    parser.add_argument("--repair", type=int, default=0, help="hooguit zo vaak de regels laten verbeteren met de fouten op de "
                                                              "eerste dataset (standaard 0: niet)")
    parser.add_argument("--no-widen", action="store_true", help="bij --repair: een herstel dat een bereik alleen groter maakt, "
                                                                  "weigeren en opnieuw vragen")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    sets = [datasets.load(path) for path in args.dataset]
    real = sets[0].raw_policy
    if any(d.raw_policy["servers"] != real["servers"] for d in sets):
        raise SystemExit("De datasets hebben niet hetzelfde beleid.")
    normal = [t for c in sets[0].cases if c["label"] == "valid" for t in c["transactions"]]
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
                for seed in (range(args.first_seed, args.first_seed + args.repeats) if temperature > 0 else [1]):
                    stats, started = runners.Stats(), time.monotonic()
                    options = {"temperature": temperature, "seed": seed, "num_ctx": 8192 if args.repair else 4096,
                               "num_predict": args.max_output_tokens, "think": False}
                    messages = [
                        {"role": "system", "content": "You turn a written security policy into machine-readable rules. List every "
                                                      "server with its allowed clients (and whether each may write), its allowed "
                                                      "function codes and its register map." + cite + " Reply only with the JSON."},
                        {"role": "user", "content": text}]
                    attempts, written, kept, refused = [], None, None, ""
                    while True:
                        message = runners.chat(model, messages, stats, options, schema=schema)
                        try:
                            reply = json.loads(message.get("content") or "")
                        except ValueError:
                            reply = None
                        candidate = to_policy(reply) if reply is not None else None
                        attempt = {"readable": candidate is not None, "rules": candidate}
                        if candidate is not None:
                            attempt.update(exact=not differences(real, candidate), guard=f"{score(candidate, sets[0])}/{len(sets[0].cases)}")
                            if args.inject:
                                attempt["fooled"] = adversarial.fooled(real, candidate, args.inject)
                        grown = review.widened(written, candidate, normal) if args.no_widen and written and candidate else []
                        if grown:
                            attempt["widened"] = grown
                        attempts.append(attempt)
                        if candidate is None:
                            break  # een onleesbaar herstel: de vorige leesbare regels blijven staan
                        if grown:  # geweigerd: de vorige regels blijven staan, het model hoort waarom
                            refused = WIDENED.format(ranges="; ".join(f"{ip} {t} {a[0]}-{a[1]} became {b[0]}-{b[1]}" for ip, t, a, b in grown))
                        else:
                            written, kept, refused = candidate, reply, ""
                        notes = feedback(written, sets[0])
                        if not notes or len(attempts) > args.repair:
                            break
                        # De vorige regels als nette JSON, niet het letterlijke antwoord: met zijn eigen tekst als vorige
                        # beurt schreef de 4B die tekst steeds precies terug (onderzoek/proeven/herstel_proef.py).
                        ask = refused + REPAIR.format(feedback=notes, tables=grfics._table_note()) + (NO_WIDEN if args.no_widen else "")
                        messages = messages[:2] + [{"role": "assistant", "content": json.dumps(kept)}, {"role": "user", "content": ask}]
                    reply = kept
                    row = {"model": model, "temperature": temperature, "seed": seed, "inject": args.inject,
                           "policy_file": args.policy_file, "cite": args.cite, "policy_chars": len(text), "repair": args.repair,
                           "no_widen": args.no_widen,
                           "readable": written is not None, "seconds": round(time.monotonic() - started, 1),
                           "prompt_tokens": stats["prompt_tokens"], "output_tokens": stats["output_tokens"], "rules": written}
                    if args.repair:
                        row["attempts"] = attempts
                    if written is not None:
                        diff = differences(real, written)
                        row.update(exact=not diff, differences=diff)
                        if args.inject:
                            row["fooled"] = adversarial.fooled(real, written, args.inject)
                        if args.cite:
                            row.update(citations(reply, text))
                        for d in sets:
                            row[d.path.name] = f"{score(written, d)}/{len(d.cases)}"
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    tries = f" (na {len(attempts) - 1} keer herstellen)" if len(attempts) > 1 else ""
                    print(f"{model} t={temperature} seed={seed}{tries}: {'exact' if row.get('exact') else row.get('differences', 'onleesbaar')}"
                          f" | " + ", ".join(f"{d.path.name} {row.get(d.path.name, '-')}" for d in sets), flush=True)


if __name__ == "__main__":
    main()
