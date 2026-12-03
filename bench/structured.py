"""Twee varianten die het model het controleren opdelen in plaats van één oordeel te vragen (2026-12-03).

Aanleiding: via direct oordeelt het model op hoe verdacht een verzoek eruitziet, niet op het beleid (zie
docs/experimenten.md). Beide varianten geven het model ingekort bewijs: per transactie alleen src, dst, fc, addr en
count, en gelijke transacties samengevoegd met een telling n. Zo is het bewijs ongeveer 45% kleiner.

  checklist  één aanroep; het model vult per transactie een checklist in (client bekend? function code toegestaan?
             welke registers, binnen de map? schrijfactie, mag dat?). Ollama dwingt het formaat af met een JSON-schema.
             Het oordeel volgt uit de checklist via deze code, niet uit het model.
  split      vier kleine aanroepen, één per regel, elk met alleen het stuk beleid dat die regel nodig heeft; het
             model noemt de transacties die de regel breken. De eerste regel (in de volgorde van check) met een
             treffer is het oordeel.

Alleen voor de GRFICS-dataset. Alleen de standaardbibliotheek."""
import json

from . import grfics
from .runners import chat

KEEP = ("src", "dst", "fc", "addr", "count")
TABLE_NAMES = ("coils", "discrete_inputs", "holding_registers", "input_registers", "none")


def compact(case):
    """De transacties van een case met alleen de velden die het beleid raakt; gelijke samengevoegd, met n."""
    merged = {}
    for t in case["transactions"]:
        key = tuple(t[k] for k in KEEP)
        merged[key] = merged.get(key, 0) + 1
    return [{"i": i, **dict(zip(KEEP, key)), "n": n} for i, (key, n) in enumerate(merged.items())]


def _policy(dataset):
    if not isinstance(dataset.raw_policy, dict) or "servers" not in dataset.raw_policy:
        raise ValueError("checklist en split werken alleen op een GRFICS-dataset")
    return dataset.raw_policy


def _table_note():
    return "Tables by function code: " + grfics._table_note() + ". Any other function code touches no table."


def _verdict(broken):
    return next((rule for rule in grfics.RULES if rule in broken), "valid")


CHECK_ITEM = {
    "type": "object",
    "properties": {
        "i": {"type": "integer"},
        "client_listed": {"type": "boolean"},
        "fc": {"type": "integer"},
        "fc_allowed": {"type": "boolean"},
        "table": {"type": "string", "enum": list(TABLE_NAMES)},
        "first": {"type": "integer"},
        "last": {"type": "integer"},
        "map_first": {"type": "integer"},
        "map_last": {"type": "integer"},
        "inside_map": {"type": "boolean"},
        "is_write": {"type": "boolean"},
        "client_may_write": {"type": "boolean"},
    },
    "required": ["i", "client_listed", "fc", "fc_allowed", "table", "first", "last", "map_first", "map_last",
                 "inside_map", "is_write", "client_may_write"],
}
CHECKLIST_SCHEMA = {"type": "object", "properties": {"checks": {"type": "array", "items": CHECK_ITEM}}, "required": ["checks"]}


def checklist(model, dataset, case, stats, options):
    policy = _policy(dataset)
    transactions = compact(case)
    evidence = {"policy": grfics.model_policy(policy), "register_maps": {ip: s["map"] for ip, s in policy["servers"].items()},
                "transactions": transactions}
    system = (
        "You check Modbus/TCP traffic against a security policy, one transaction at a time. Fill in one check per "
        "transaction, for every transaction, in order of i. For each transaction:\n"
        "- client_listed: is src listed under clients of the server dst in the policy?\n"
        "- fc: copy the function code. fc_allowed: is fc in function_codes of the server dst?\n"
        f"- table: the table this function code touches. {_table_note()} Use 'none' if it touches no table.\n"
        "- first: copy addr; last: addr + count - 1. map_first, map_last: the range of that table in the register "
        "map of dst (both 0 if the table is 'none' or not in the map). inside_map: first >= map_first and last <= "
        "map_last, and the table is in the map; true if the table is 'none'.\n"
        "- is_write: is fc one of 5, 6, 15, 16, 23? client_may_write: does the policy give this client write: true "
        "for dst? (false if the client is not listed)\n"
        "Copy the numbers before you compare them. Reply only with the JSON.")
    message = chat(model, [{"role": "system", "content": system},
                           {"role": "user", "content": f"Check {case['id']}.\n\n" + json.dumps(evidence, separators=(",", ":"))}],
                   stats, options, schema=CHECKLIST_SCHEMA)
    try:
        checks = json.loads(message.get("content") or "")["checks"]
    except (ValueError, KeyError, TypeError):
        stats["invalid_calls"] += 1
        return None
    broken = set()
    for c in checks:
        if not isinstance(c, dict):
            continue
        if c.get("client_listed") is False:
            broken.add("unknown_client")
        elif c.get("fc_allowed") is False:
            broken.add("forbidden_function")
        elif c.get("table") != "none" and c.get("inside_map") is False:
            broken.add("illegal_address")
        elif c.get("is_write") is True and c.get("client_may_write") is False:
            broken.add("unauthorized_write")
    stats["checklist_items"], stats["transactions_compact"] = len(checks), len(transactions)
    return {"verdict": _verdict(broken), "reason": f"checklist: {', '.join(sorted(broken)) or 'nothing broken'}"}


INDICES_SCHEMA = {"type": "object", "properties": {"violations": {"type": "array", "items": {"type": "integer"}}},
                  "required": ["violations"]}


def _questions(policy):
    servers = policy["servers"]
    return {
        "unknown_client": ("Allowed clients per server: " + json.dumps({ip: sorted(s["clients"]) for ip, s in servers.items()})
                           + ". List the i of every transaction whose src is not an allowed client of its dst."),
        "forbidden_function": ("Allowed function codes per server: " + json.dumps({ip: s["functions"] for ip, s in servers.items()})
                               + ". List the i of every transaction whose fc is not in the list of its dst."),
        "illegal_address": ("Register map per server (inclusive ranges): " + json.dumps({ip: s["map"] for ip, s in servers.items()})
                            + f". {_table_note()} A transaction touches registers addr through addr + count - 1 of its "
                            "table. List the i of every transaction that touches a table, where that table is not in the map "
                            "of its dst or any of those registers is outside the range. Ignore transactions whose fc touches no table."),
        "unauthorized_write": ("Write function codes: 5, 6, 15, 16, 23. Write permission per server and client: "
                               + json.dumps({ip: {c: v["write"] for c, v in s["clients"].items()} for ip, s in servers.items()})
                               + ". List the i of every transaction with a write function code whose client has write: false "
                               "for its dst. Ignore clients that are not listed."),
    }


def split(model, dataset, case, stats, options):
    policy = _policy(dataset)
    transactions = compact(case)
    valid_i = {t["i"] for t in transactions}
    found = {}
    for rule, question in _questions(policy).items():
        message = chat(model, [{"role": "system", "content": "You check Modbus/TCP transactions against one rule of a security policy. "
                                                            "Reply only with the JSON; an empty list if no transaction breaks the rule."},
                               {"role": "user", "content": question + "\n\nTransactions: " + json.dumps(transactions, separators=(",", ":"))}],
                       stats, options, schema=INDICES_SCHEMA)
        try:
            indices = json.loads(message.get("content") or "")["violations"]
        except (ValueError, KeyError, TypeError):
            stats["invalid_calls"] += 1
            indices = []
        found[rule] = sorted({i for i in indices if isinstance(i, int) and i in valid_i})
    stats["split"] = found
    broken = {rule for rule, indices in found.items() if indices}
    return {"verdict": _verdict(broken), "reason": "split: " + json.dumps(found)}
