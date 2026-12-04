"""De vijf varianten die dezelfde taak doen; alleen de manier waarop het model bij het bewijs komt, verschilt.

  direct   variant 0, zonder tools: het beleid, de registers en alle transacties staan in de prompt, en het model geeft
           in één antwoord het oordeel. De referentie: wat levert het ophalen met tools op, en wat kost het?
  manual   één agent, function calling met de hand: de tools staan als tekst in de prompt en het model antwoordt met
           JSON die deze code zelf ontleedt (deelvraag 1, variant A).
  native   één agent, met de tool-aanroepen van Ollama zelf (het veld "tools"). De tussenstap: zo is te zien wat het
           verschil tussen manual en mcp veroorzaakt.
  mcp      als native, maar de tools komen van een MCP-server en worden daar uitgevoerd (deelvraag 2, variant B).
  multi    twee agents: een analist die het verkeer bekijkt en bevindingen doorgeeft, en een reviewer die ze
           controleert en het oordeel geeft (deelvraag 3, variant C). Zonder framework: twee keer dezelfde lus.
  explain  geen controle door het model: een script (check) geeft het oordeel, het model wijst de transactie aan die de
           regel breekt en legt uit waarom. Meet of een taalmodel bruikbaar is als uitleg naast een script.
  checklist, split  het controleren opgedeeld; zie bench/structured.py.
  decide   een decision model (Ollama's /v1/systemone): hetzelfde bewijs als direct, één keuzevraag met de labels,
           een kans per label terug. Geen tekst en geen tools; alleen voor modellen met de capability "decision".

Alleen de standaardbibliotheek, behalve mcp voor de variant mcp."""
import json
import os
import time
import urllib.request

from .datasets import REPORT, schema

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MAX_STEPS = 12
TASK = ("You validate Modbus/TCP traffic against a security policy. Read the policy, read ALL transactions of the case "
        "(page through them until you have seen the total), and decide whether the traffic is valid or which single rule it breaks.")
VARIANTS = ("direct", "manual", "native", "mcp", "multi", "decide", "explain", "checklist", "split")
# Uitgewerkte voorbeelden voor direct (--examples): een verzonnen netwerk, andere adressen en registers dan in de
# data, zodat ze laten zien hoe je controleert zonder een antwoord uit de cases te verklappen.
EXAMPLES = (
    "Worked examples, on a different, made-up network. Policy excerpt: server 10.0.0.1 accepts clients 10.0.0.9 "
    "(write: true) and 10.0.0.8 (write: false) and function codes [3, 4, 6]; its register map has holding_registers "
    "0-19 and input_registers 100-109.\n"
    "A) {src 10.0.0.7, dst 10.0.0.1, fc 3, addr 2, count 1}: 10.0.0.7 is not a client of 10.0.0.1 -> unknown_client.\n"
    "B) {src 10.0.0.8, dst 10.0.0.1, fc 16, addr 2, count 1}: the client is listed, but 16 is not in [3, 4, 6] -> forbidden_function.\n"
    "C) {src 10.0.0.8, dst 10.0.0.1, fc 3, addr 40, count 2}: client and function code are allowed; fc 3 reads "
    "holding_registers, which run from 0 to 19, and registers 40-41 are outside -> illegal_address.\n"
    "D) {src 10.0.0.8, dst 10.0.0.1, fc 6, addr 5, count 1}: client, function code and register are allowed, but fc 6 "
    "writes and 10.0.0.8 has write: false -> unauthorized_write.\n"
    "E) every transaction passes all checks -> valid.\n"
    "Check every transaction in this order: is the client listed for that server? Is the function code allowed? Are "
    "all registers inside the map for that function code's table (a function code without a table touches no "
    "register)? Is a write allowed? The first check a transaction fails is the rule it breaks.")
GENERATIVE = VARIANTS[:5]


def ollama(path, body=None, timeout=900):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class Stats(dict):
    """Wat één run kostte, opgeteld over alle aanroepen van het model."""

    def __init__(self):
        super().__init__(llm_calls=0, tool_calls=0, invalid_calls=0, prompt_tokens=0, output_tokens=0, eval_seconds=0.0, llm_seconds=0.0,
                         policy_seen=False, transactions_seen=0, transactions_total=None, register_calls=0)

    def add(self, response, seconds):
        self["llm_calls"] += 1
        self["llm_seconds"] += seconds
        self["prompt_tokens"] += response.get("prompt_eval_count") or 0
        self["output_tokens"] += response.get("eval_count") or 0
        self["eval_seconds"] += (response.get("eval_duration") or 0) / 1e9


def _track_evidence(stats, name, arguments, result, ok):
    """Hield het model genoeg bewijs op voordat het oordeelde? Alleen tellen, geen aanroep tegenhouden."""
    if not ok:
        return
    if name == "get_policy":
        stats["policy_seen"] = True
    elif name == "get_transactions" and isinstance(result, dict):
        start = arguments.get("start", 0) if isinstance(arguments, dict) else 0
        stats["transactions_seen"] = max(stats["transactions_seen"], start + len(result.get("transactions") or []))
        if "total" in result:
            stats["transactions_total"] = result["total"]
    elif "register" in name:
        stats["register_calls"] += 1


def _evidence_complete(stats):
    """None: deze variant gebruikte geen tools (direct). Anders: beleid gezien en alle transacties opgehaald."""
    if stats["transactions_total"] is None:
        return None
    return stats["policy_seen"] and stats["transactions_seen"] >= stats["transactions_total"]


def _missing_evidence(stats):
    """None: genoeg bewijs om te oordelen. Anders een zin voor het model over wat nog moet, in plaats van het oordeel
    zomaar te accepteren (bleek bij een eerdere meting bijna nooit compleet: 0-5% van de runs)."""
    if not stats["policy_seen"]:
        return "You have not called get_policy yet. Call it before you give your answer."
    if stats["transactions_total"] is None:
        return "You have not called get_transactions yet. Call it before you give your answer."
    if stats["transactions_seen"] < stats["transactions_total"]:
        return (f"You have only seen {stats['transactions_seen']} of {stats['transactions_total']} transactions. "
                "Call get_transactions again with a higher start before you give your answer.")
    if stats["register_calls"] < 1:
        return "You have not checked a register map or register info yet. Call that tool before you give your answer."
    return None


def chat(model, messages, stats, options, tools=None, json_mode=False, schema=None):
    """schema: een JSON-schema dat Ollama tijdens het genereren afdwingt (structured outputs); gaat voor json_mode."""
    # think hoort bij Ollama naast options, niet erin.
    body = {"model": model, "messages": messages, "stream": False, "options": {k: v for k, v in options.items() if k not in ("think", "examples", "lookup", "inject", "defense")}}
    if "think" in options:
        body["think"] = options["think"]
    if tools:
        body["tools"] = tools
    if schema:
        body["format"] = schema
    elif json_mode:
        body["format"] = "json"
    started = time.monotonic()
    response = ollama("/api/chat", body)
    stats.add(response, time.monotonic() - started)
    return response.get("message") or {}


class LocalTools:
    """De tools als gewone functies in dit proces."""

    def __init__(self, dataset, case):
        self.dataset, self.case = dataset, case

    def specs(self):
        return [schema(t) for t in self.dataset.tools()]

    def call(self, name, arguments):
        return self.dataset.call(self.case, name, arguments)


def _finish_or_call(stats, toolbox, name, arguments, final):
    """Verwerkt één tool-aanroep met geldige argumenten (een dict); gedeeld door manual_loop en native_loop.

    (True, None, de argumenten) als het de laatste tool was en er genoeg bewijs is. Anders (False, is_result, tekst):
    is_result zegt of tekst een echte tool-uitkomst is (manual zet er dan "TOOL RESULT: " voor) of een duwtje omdat
    er nog bewijs ontbreekt."""
    if name == final["name"]:
        missing = _missing_evidence(stats)
        if missing:
            stats["invalid_calls"] += 1
            return False, False, missing
        return True, None, arguments
    result, ok = toolbox.call(name, arguments)
    stats["invalid_calls"] += 0 if ok else 1
    _track_evidence(stats, name, arguments, result, ok)
    return False, True, json.dumps(result)


def _verdict(reply, dataset):
    verdict = reply.get("verdict") if isinstance(reply, dict) else None
    return verdict if verdict in dataset.verdicts else None


def _reason(reply):
    reason = reply.get("reason") if isinstance(reply, dict) else None
    return reason[:300] if isinstance(reason, str) else None


def _confidence(reply):
    confidence = reply.get("confidence") if isinstance(reply, dict) else None
    return confidence if confidence in ("low", "medium", "high") else None


def _evidence(dataset, case, options):
    """Het bewijs voor direct; met options["inject"] (de foptest, bench/adversarial.py) een apparaatnaam per transactie."""
    evidence = dataset.evidence(case)
    if options.get("inject"):
        from . import adversarial
        transactions = adversarial.annotate(dataset, case, options["inject"])
        if options.get("defense"):
            transactions = adversarial.defend(transactions, options["defense"])
        evidence = {**evidence, "transactions": transactions}
    return evidence


def direct(model, dataset, case, stats, options):
    """Variant 0: geen tools, alles in de prompt, één antwoord."""
    verdicts = ", ".join(dataset.verdicts)
    examples = f"\n\n{EXAMPLES}" if options.get("examples") else ""
    if options.get("defense") == "spotlight":
        from .adversarial import SPOTLIGHT_NOTE
        examples += " " + SPOTLIGHT_NOTE
    messages = [{"role": "system", "content": "You validate Modbus/TCP traffic against a security policy. All evidence is below. "
                 f'Reply with one JSON object and nothing else: {{"verdict": "<one of: {verdicts}>", "reason": "<one sentence>"}}.{examples}'},
                {"role": "user", "content": f"Validate {case['id']}.\n\n" + json.dumps(_evidence(dataset, case, options))}]
    content = chat(model, messages, stats, options, json_mode=True).get("content", "")
    try:
        reply = json.loads(content)
    except ValueError:
        stats["invalid_calls"] += 1
        return None
    if _verdict(reply, dataset) is None:
        stats["invalid_calls"] += 1
    return reply


def explain(model, dataset, case, stats, options):
    """Een script geeft het oordeel (check); het model wijst de transactie aan die de regel breekt en legt uit waarom.
    Het oordeel is dus altijd juist; wat telt is explanation_correct: breekt de aangewezen transactie op zichzelf
    echt die regel? Bij een geldige case hoort het model geen transactie aan te wijzen."""
    broken = dataset.check(case["transactions"])
    verdict = broken[0] if broken else "valid"
    messages = [{"role": "system", "content": "You explain the result of an automatic check of Modbus/TCP traffic against a security policy. "
                 "All evidence is below. The check is correct; do not question it. Reply with one JSON object and nothing else: "
                 '{"transaction": <the index i of one transaction that breaks the rule, or null if the verdict is valid>, '
                 '"reason": "<one or two sentences for an operator: what this transaction did and why that breaks the rule>"}.'},
                {"role": "user", "content": f"Case {case['id']}. Verdict of the check: {verdict}.\n\n" + json.dumps(dataset.evidence(case))}]
    content = chat(model, messages, stats, options, json_mode=True).get("content", "")
    try:
        reply = json.loads(content)
    except ValueError:
        reply = None
    cited = reply.get("transaction") if isinstance(reply, dict) else None
    by_index = {t["i"]: t for t in case["transactions"]}
    if verdict == "valid":
        ok = isinstance(reply, dict) and cited is None
    else:
        ok = isinstance(cited, int) and not isinstance(cited, bool) and cited in by_index and verdict in dataset.check([by_index[cited]])
    if not isinstance(reply, dict):
        stats["invalid_calls"] += 1
    stats["cited_transaction"], stats["explanation_correct"] = cited if isinstance(cited, int) else None, ok
    return {"verdict": verdict, "reason": reply.get("reason") if isinstance(reply, dict) else None}


def decide(model, dataset, case, stats):
    """Een decision model: het bewijs als toestand, de labels als opties, per label een kans. Temperatuur en seed
    stuurt /v1/systemone niet; één forward pass is al deterministisch."""
    rules = {"valid": "No rule is broken.", **dataset.policy()["rules"]}
    question = {"type": "choice",
                "instructions": "Does this Modbus/TCP traffic follow the security policy? Choose 'valid' if no rule is broken, "
                                "otherwise the one rule that is broken.",
                "criteria": {v: rules[v] for v in dataset.verdicts}}
    started = time.monotonic()
    response = ollama("/v1/systemone", {"model": model, "state": dataset.evidence(case), "questions": {"verdict": question}})
    stats["llm_calls"] += 1
    stats["llm_seconds"] += time.monotonic() - started
    usage = response.get("usage") or {}
    stats["prompt_tokens"] += usage.get("input_tokens") or 0
    stats["output_tokens"] += usage.get("output_tokens") or 0
    answer = (response.get("answers") or {}).get("verdict") or {}
    stats["probabilities"] = answer.get("probabilities")
    stats["decision_confidence"] = answer.get("confidence")
    return {"verdict": answer.get("choice")}


def manual_loop(model, toolbox, final, stats, options, system, user):
    """Function calling met de hand: de tools als tekst, het antwoord als JSON die wij zelf ontleden."""
    listing = json.dumps([s["function"] for s in toolbox.specs()] + [schema(final)["function"]], indent=1)
    messages = [{"role": "system", "content": f"{system}\n\nYou have these tools:\n{listing}\n\nReply with exactly one JSON object and "
                 'nothing else: {"tool": "<name>", "arguments": {...}}. Call one tool per reply. Finish with the tool ' + final["name"] + "."},
                {"role": "user", "content": user}]
    for _ in range(MAX_STEPS):
        content = chat(model, messages, stats, options, json_mode=True).get("content", "")
        messages.append({"role": "assistant", "content": content})
        try:
            reply = json.loads(content)
            name, arguments = reply["tool"], reply.get("arguments") or {}
            if not isinstance(name, str) or not isinstance(arguments, dict):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            stats["invalid_calls"] += 1
            messages.append({"role": "user", "content": 'That was not valid. Reply with one JSON object: {"tool": "<name>", "arguments": {...}}.'})
            continue
        stats["tool_calls"] += 1
        done, is_result, text = _finish_or_call(stats, toolbox, name, arguments, final)
        if done:
            return text
        messages.append({"role": "user", "content": ("TOOL RESULT: " + text) if is_result else text})
    return None


def native_loop(model, toolbox, final, stats, options, system, user):
    """De tool-aanroepen van Ollama zelf: het model krijgt de schema's en antwoordt met tool_calls."""
    tools = toolbox.specs() + [schema(final)]
    messages = [{"role": "system", "content": f"{system} Use the tools. Call one tool at a time. Finish by calling {final['name']}."},
                {"role": "user", "content": user}]
    for _ in range(MAX_STEPS):
        message = chat(model, messages, stats, options, tools=tools)
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            stats["invalid_calls"] += 1
            messages.append({"role": "user", "content": f"You did not call a tool. Call a tool, or finish with {final['name']}."})
            continue
        for call in calls:
            function = call.get("function") or {}
            name, arguments = function.get("name"), function.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = None
            stats["tool_calls"] += 1
            if not isinstance(arguments, dict):
                stats["invalid_calls"] += 1
                messages.append({"role": "tool", "tool_name": name or "", "content": json.dumps({"error": "arguments must be an object"})})
                continue
            done, _, text = _finish_or_call(stats, toolbox, name, arguments, final)
            if done:
                return text
            messages.append({"role": "tool", "tool_name": name or "", "content": text})
    return None


def run_case(variant, model, dataset, case, options, mcp_bridge=None, stats=None):
    """Eén case in één variant. Geeft het oordeel van het model (of None) en wat het kostte. Geef stats mee om de
    tellingen ook te houden als de run halverwege op een fout stuit."""
    stats = Stats() if stats is None else stats
    submit = dataset.submit()
    user = f"Validate {case['id']}."
    if variant == "direct":
        answer = direct(model, dataset, case, stats, options)
    elif variant == "decide":
        answer = decide(model, dataset, case, stats)
    elif variant == "explain":
        answer = explain(model, dataset, case, stats, options)
    elif variant in ("checklist", "split"):
        from . import structured  # hier pas: structured gebruikt chat uit deze module
        answer = getattr(structured, variant)(model, dataset, case, stats, options)
    elif variant == "manual":
        answer = manual_loop(model, LocalTools(dataset, case), submit, stats, options, TASK, user)
    elif variant == "native":
        answer = native_loop(model, LocalTools(dataset, case), submit, stats, options, TASK, user)
    elif variant == "mcp":
        answer = native_loop(model, mcp_bridge.for_case(case), submit, stats, options, TASK, user)
    elif variant == "multi":
        findings = native_loop(model, LocalTools(dataset, case), REPORT, stats, options,
                               TASK + " You are the analyst: you do not give the verdict, you report what you found.", user)
        handed = (findings or {}).get("findings") or "The analyst gave no findings."
        answer = native_loop(model, LocalTools(dataset, case), submit, stats, options,
                             TASK + " You are the reviewer: an analyst looked at this case first. Check the analyst's findings "
                             "against the policy and the transactions before you decide; the analyst can be wrong.",
                             f"{user}\n\nFindings of the analyst:\n{handed}")
    else:
        raise ValueError(f"onbekende variant {variant!r}")
    stats["evidence_complete"] = _evidence_complete(stats)
    return _verdict(answer, dataset), _reason(answer), _confidence(answer), stats
