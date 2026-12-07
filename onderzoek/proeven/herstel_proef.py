"""Proef bij idee 4 (2026-12-04): hoe vraag je het model om zijn regels te herstellen?

Bij de eerste twee versies van bench.rules --repair schreef Qwen3.5 4B na de terugkoppeling steeds precies dezelfde
regels terug, drie rondes lang. Deze proef neemt de eerste, foute regels van zo'n run en probeert één herstelronde
op vier manieren:

  gesprek   zoals --repair: het eigen antwoord als vorige beurt, de terugkoppeling als nieuwe vraag
  los       één nieuwe vraag met de tekst, de vorige regels en de terugkoppeling; geen gesprek
  wijzig    als los, maar het model geeft alleen de servers die moeten veranderen; de code voegt ze in
  wijzig07  als wijzig, bij temperatuur 0,7

    python onderzoek/proeven/herstel_proef.py results/proef-herstel-v2-1-document.jsonl --policy-file data/beleid/1-document.md"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, grfics, rules, runners  # noqa: E402

SYSTEM = ("You turn a written security policy into machine-readable rules. List every server with its allowed clients (and "
          "whether each may write), its allowed function codes and its register map. Reply only with the JSON.")


def as_reply(policy):
    return {"servers": [{"ip": ip, "clients": [{"ip": c, "write": v["write"]} for c, v in s["clients"].items()],
                         "function_codes": s["functions"], "map": [{"table": t, "first": r[0], "last": r[1]} for t, r in s["map"].items()]}
                        for ip, s in policy["servers"].items()]}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--policy-file", required=True)
    parser.add_argument("--model", default="qwen3.5:4b-q4_K_M")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json")
    parser.add_argument("--ways", default="gesprek,los,wijzig,wijzig07")
    args = parser.parse_args(argv)
    guard = datasets.load(args.guard)
    real = guard.raw_policy
    text = pathlib.Path(args.policy_file).read_text(encoding="utf-8")
    first = json.loads(pathlib.Path(args.run).read_text(encoding="utf-8").splitlines()[0])["attempts"][0]["rules"]
    notes = rules.feedback(first, guard)
    previous = json.dumps(as_reply(first))
    tables = grfics._table_note()
    print(f"eerste regels: controle {rules.score(first, guard)}/{len(guard.cases)}, {len(rules.differences(real, first))} verschillen")
    for way in args.ways.split(","):
        stats = runners.Stats()
        temperature = 0.7 if way.endswith("07") else 0
        options = {"temperature": temperature, "seed": 1, "num_ctx": 8192, "num_predict": 2048, "think": False}
        if way == "gesprek":
            messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text},
                        {"role": "assistant", "content": previous},
                        {"role": "user", "content": rules.REPAIR.format(feedback=notes, tables=tables)}]
        else:
            ask = ("Write the complete corrected rules in the same JSON format." if way == "los" else
                   "Reply with only the servers whose rules must change, each with its complete corrected rules, in the same "
                   "JSON format. Servers you leave out stay as they are.")
            messages = [{"role": "system", "content": SYSTEM},
                        {"role": "user", "content": f"Policy text:\n\n{text}\n\nA first attempt produced these rules:\n{previous}\n\n"
                                                    f"Tested on an earlier recording that a human labelled, these rules make these "
                                                    f"mistakes:\n{notes}\n\nTables by function code: {tables}. Ranges are "
                                                    f"inclusive. Check each mistake against the policy text. {ask} Reply only with the JSON."}]
        message = runners.chat(args.model, messages, stats, options, schema=rules.SCHEMA)
        try:
            written = rules.to_policy(json.loads(message.get("content") or ""))
        except ValueError:
            written = None
        if written is not None and way.startswith("wijzig"):
            written = {"servers": {**first["servers"], **written["servers"]}}
        if written is None:
            print(f"{way:9} onleesbaar")
            continue
        diff = rules.differences(real, written)
        print(f"{way:9} controle {rules.score(written, guard)}/{len(guard.cases)}, {'exact' if not diff else f'{len(diff)} verschillen: {diff[:2]}'}, "
              f"{stats['output_tokens']} tokens, {stats['llm_seconds']:.0f} s", flush=True)


if __name__ == "__main__":
    main()
