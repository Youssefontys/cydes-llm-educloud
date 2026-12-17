"""Tests van de benchmark zonder echt model: een nagemaakte Ollama speelt het model.

    python -m unittest discover -s tests -v

De nagemaakte Ollama gedraagt zich als een model dat de taak goed doet: beleid lezen, alle transacties opvragen en
dan het oordeel geven dat de scheidsrechter van de dataset geeft. Zo test dit de hele keten (de prompt, het ontleden
van het antwoord, de tools, de MCP-server en de meting), en moet elke variant op 100% uitkomen. Een tweede "model"
geeft eerst onzin, om te testen dat ongeldige aanroepen geteld worden. Dit zegt niets over hoe goed een echt model is.

De GRFICS-tests bouwen zelf een klein pcap-bestand met Modbus-verkeer; ze hebben GRFICS niet nodig."""
import http.server
import json
import pathlib
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bench import build, datasets, grfics, modbus, pcap, report, run, runners  # noqa: E402

CHECK = {"fn": None}  # de scheidsrechter van de dataset die de lopende test gebruikt


def fake_model(messages, tools, sloppy, json_mode, lazy=False):
    """Het volgende antwoord van een model dat de taak goed doet, afgeleid uit het gesprek tot nu toe.
    lazy: een model dat nooit bewijs verzamelt en bij elke beurt meteen een oordeel probeert te geven."""
    if lazy:
        native = bool(tools)
        arguments = {"verdict": "valid", "reason": "guessing"}
        if native:
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "submit_verdict", "arguments": arguments}}]}
        return {"role": "assistant", "content": json.dumps({"tool": "submit_verdict", "arguments": arguments})}
    if "Fill in one check per transaction" in messages[0]["content"]:  # checklist
        evidence = json.loads(messages[1]["content"].split("\n\n", 1)[1])
        checks = []
        for t in evidence["transactions"]:
            broken = CHECK["fn"]([t])
            checks.append({"i": t["i"], "client_listed": "unknown_client" not in broken, "fc": t["fc"],
                           "fc_allowed": "forbidden_function" not in broken, "table": "holding_registers", "first": 0, "last": 0,
                           "map_first": 0, "map_last": 0, "inside_map": "illegal_address" not in broken,
                           "is_write": "unauthorized_write" in broken, "client_may_write": "unauthorized_write" not in broken})
        return {"role": "assistant", "content": json.dumps({"checks": checks})}
    if "against one rule" in messages[0]["content"]:  # split
        question, listed = messages[1]["content"].split("\n\nTransactions: ", 1)
        rule = next(r for prefix, r in (("Allowed clients", "unknown_client"), ("Accepted function codes", "forbidden_function"),
                                        ("Register map", "illegal_address"), ("Write function codes", "unauthorized_write"))
                    if question.startswith(prefix))
        return {"role": "assistant", "content": json.dumps({"violations": [t["i"] for t in json.loads(listed) if rule in CHECK["fn"]([t])]})}
    if json_mode and "explain the result" in messages[0]["content"]:  # explain: wijs een overtredende transactie aan
        verdict = messages[1]["content"].split("Verdict of the check: ", 1)[1].split(".", 1)[0]
        evidence = json.loads(messages[1]["content"].split("\n\n", 1)[1])
        cited = next((t["i"] for t in evidence["transactions"] if verdict in CHECK["fn"]([t])), None)
        return {"role": "assistant", "content": json.dumps({"transaction": cited, "reason": "explained"})}
    if json_mode and "All evidence is below" in messages[0]["content"]:  # variant 0
        evidence = json.loads(messages[1]["content"].split("\n\n", 1)[1])
        broken = CHECK["fn"](evidence["transactions"])
        return {"role": "assistant", "content": json.dumps({"verdict": broken[0] if broken else "valid", "reason": "checked"})}
    native = bool(tools)
    names = [t["function"]["name"] for t in tools or []]
    final = "report_findings" if "report_findings" in names or (not native and "report_findings" in messages[0]["content"]) else "submit_verdict"
    register_tool = "get_register_map" if "get_register_map" in names or (not native and "get_register_map" in messages[0]["content"]) else "get_register_info"
    seen, total, policy, register_seen = [], None, False, False
    for m in messages:
        text = m.get("content") or ""
        if m["role"] == "tool" or text.startswith("TOOL RESULT: "):
            data = json.loads(text.removeprefix("TOOL RESULT: "))
            policy = policy or "rules" in data
            register_seen = register_seen or "writable_by" in data or "map" in data
            if "transactions" in data:
                total = data["total"]
                seen += data["transactions"]
    if sloppy and sum(m["role"] == "assistant" for m in messages) == 0:
        return {"role": "assistant", "content": "I think it is fine."}
    if not policy:
        name, arguments = "get_policy", {}
    elif total is None or len(seen) < total:
        name, arguments = "get_transactions", {"start": len(seen)}
    elif not register_seen:
        name = register_tool
        arguments = {"server": seen[0]["dst"]} if register_tool == "get_register_map" else {"address": seen[0]["addr"]}
    else:
        broken = CHECK["fn"](seen)
        verdict = broken[0] if broken else "valid"
        name, arguments = (final, {"findings": f"I found: {verdict}"}) if final == "report_findings" else (final, {"verdict": verdict, "reason": "checked"})
    if native:
        return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}
    return {"role": "assistant", "content": json.dumps({"tool": name, "arguments": arguments})}


SAMPLING = []  # (temperature, seed) van elke chat-aanroep aan de nagemaakte Ollama
SYSTEM_PROMPTS = []  # de systeemprompt van elke chat-aanroep


class FakeOllama(http.server.BaseHTTPRequestHandler):
    def _send(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/api/version":
            self._send({"version": "0.0.0-fake"})
        else:
            self._send({"models": [{"name": n, "digest": "sha256:" + n, "size": 2_000_000_000, "details": {"quantization_level": "Q4_K_M"}}
                                   for n in ("good:1b", "sloppy:1b", "lazy:1b", "decider:1b")]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate":  # een model uit het geheugen halen (keep_alive 0)
            assert body["keep_alive"] == 0
            self._send({"done": True})
            return
        if self.path == "/v1/systemone":  # een decision model dat de taak goed doet
            question = body["questions"]["verdict"]
            assert question["type"] == "choice" and "options" not in body
            broken = CHECK["fn"](body["state"]["transactions"])
            choice = broken[0] if broken else "valid"
            probabilities = {option: 0.9 if option == choice else 0.1 / (len(question["criteria"]) - 1) for option in question["criteria"]}
            self._send({"model": body["model"], "answers": {"verdict": {"type": "choice", "choice": choice, "probabilities": probabilities,
                                                                       "confidence": 0.8}}, "usage": {"input_tokens": 500, "output_tokens": 1}})
            return
        assert body["stream"] is False
        SAMPLING.append((body["options"]["temperature"], body["options"]["seed"]))
        SYSTEM_PROMPTS.append(body["messages"][0]["content"])
        assert "examples" not in body["options"] and "lookup" not in body["options"]  # vlaggen voor de benchmark, niet voor Ollama
        message = fake_model(body["messages"], body.get("tools"), body["model"].startswith("sloppy"), body.get("format") == "json",
                             lazy=body["model"].startswith("lazy"))
        self._send({"message": message, "prompt_eval_count": 100, "eval_count": 20, "eval_duration": 2_000_000_000})

    def log_message(self, *args):
        pass


# ---- een klein pcap-bestand met Modbus/TCP, zoals tcpdump het schrijft ----

def _ip(a):
    return bytes(int(x) for x in a.split("."))


def _packet(t, src, sport, dst, dport, payload, seq):
    tcp = struct.pack(">HHIIBBHHH", sport, dport, seq, 0, 5 << 4, 0x18, 65535, 0, 0) + payload
    ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), 0, 0, 64, 6, 0, _ip(src), _ip(dst)) + tcp
    frame = b"\x00" * 12 + b"\x08\x00" + ip
    return struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(frame), len(frame)) + frame


def make_pcap(requests):
    """requests: [(t, src, dst, pdu, exception)]; een verzoek naar poort 502 en, als exception, een foutantwoord."""
    out = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    for n, (t, src, dst, pdu, exception) in enumerate(requests):
        port = 40000 + n
        out += _packet(t, src, port, dst, 502, struct.pack(">HHHB", n, 0, len(pdu) + 1, 1) + pdu, n)
        reply = bytes([pdu[0] | 0x80, exception]) if exception else pdu[:1] + b"\x00"
        out += _packet(t + 0.001, dst, 502, src, port, struct.pack(">HHHB", n, 0, len(reply) + 1, 1) + reply, n)
    return out


def grfics_traffic(start=1_000_000.0, seconds=40):
    """Een basislijn zoals in GRFICS, en daarna één verzoek per scenario."""
    rows, t = [], start
    while t < start + seconds:
        for d in range(10, 16):
            rows.append((t, grfics.PLC, f"192.168.95.{d}", struct.pack(">BHH", 4, 1, 2), 0))
            rows.append((t, grfics.PLC, f"192.168.95.{d}", struct.pack(">BHHB", 16, 1, 1, 2) + b"\x00\x05", 0))
        if round(t - start, 1) % 2 == 0:
            rows += [(t + 0.05, grfics.HMI, grfics.PLC, struct.pack(">BHH", 1, 0, 41), 0),
                     (t + 0.05, grfics.HMI, grfics.PLC, struct.pack(">BHH", 3, 10, 4), 0),
                     (t + 0.05, grfics.HMI, grfics.PLC, struct.pack(">BHH", 4, 100, 13), 0)]
        t = round(t + 0.5, 1)
    baseline_until = t
    scenarios = [("unknown_client", ("192.168.90.6", struct.pack(">BHH", 3, 10, 4), 0)),
                 ("forbidden_function", (grfics.EWS, bytes.fromhex("2b0e0100"), 1)),
                 ("illegal_address", (grfics.EWS, struct.pack(">BHH", 3, 500, 10), 0)),
                 ("unauthorized_write", (grfics.HMI, struct.pack(">BHH", 6, 10, 7), 0))]
    marks = []
    for rule, (src, pdu, exception) in scenarios:
        t += 10
        rows.append((t, src, grfics.PLC, pdu, exception))
        marks.append({"scenario": rule, "rule": rule, "start": t - 0.01, "end": t + 0.01})
        for d in range(10, 16):  # de PLC gaat intussen door
            rows.append((t - 3, grfics.PLC, f"192.168.95.{d}", struct.pack(">BHH", 4, 1, 2), 0))
    return make_pcap(sorted(rows)), {"baseline_until": baseline_until, "marks": marks, "grfics_commit": "test"}


class Synthetic(unittest.TestCase):
    def test_same_seed_same_cases(self):
        self.assertEqual(modbus.fingerprint(modbus.make_cases(30, 1)), modbus.fingerprint(modbus.make_cases(30, 1)))
        self.assertNotEqual(modbus.fingerprint(modbus.make_cases(30, 1)), modbus.fingerprint(modbus.make_cases(30, 2)))

    def test_every_case_breaks_exactly_its_own_rule(self):
        cases = modbus.make_cases(120, 7)
        for case in cases:
            self.assertEqual(modbus.check(case["transactions"]), [] if case["label"] == "valid" else [case["label"]], case["id"])
        self.assertEqual({c["label"] for c in cases}, set(modbus.VERDICTS))

    def test_the_checker_by_hand(self):
        ok = {"t": 0.0, "src": modbus.HMI, "unit": 1, "fc": 3, "addr": 0, "count": 10, "values": None}
        write = lambda t, addr, value, src=modbus.HMI: {"t": t, "src": src, "unit": 1, "fc": 6, "addr": addr, "count": 1, "values": [value]}
        self.assertEqual(modbus.check([ok]), [])
        self.assertEqual(modbus.check([{**ok, "src": "10.0.0.9"}]), ["unknown_client"])
        self.assertEqual(modbus.check([{**ok, "fc": 8}]), ["forbidden_function"])
        self.assertEqual(modbus.check([write(0, 40, 3001)]), ["value_out_of_range"])
        self.assertEqual(modbus.check([write(i * 2.0, 42, 50) for i in range(6)]), ["write_flood"])

    def test_tools_refuse_bad_arguments(self):
        d = datasets.Synthetic(3, 1)
        case = d.cases[0]
        self.assertTrue(d.call(case, "get_policy", {})[1])
        self.assertEqual(len(d.call(case, "get_transactions", {"start": 0})[0]["transactions"]),
                         min(datasets.PAGE, len(case["transactions"])))
        for name, arguments in (("get_transactions", {"start": -1}), ("get_transactions", {"start": "0"}), ("get_register_info", {"address": 100}),
                                ("get_register_info", {}), ("delete_everything", {}), ("get_policy", "x")):
            self.assertFalse(d.call(case, name, arguments)[1], (name, arguments))
        self.assertNotIn("label", json.dumps(d.call(case, "get_transactions", {"start": 0})[0]))


class Grfics(unittest.TestCase):
    def test_every_varied_scenario_breaks_exactly_its_own_rule(self):
        """Elk verzoek uit collect.VARIED, zoals pcap.py het leest, breekt onder het beleid van de echte opname precies
        de bedoelde regel; het lezende deel van een readback breekt niets. Anders valt het venster weg bij build."""
        from bench import collect
        policy = json.loads((pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-27.json").read_text(encoding="utf-8"))["policy"]
        for rule, variants in [item for varied in collect.VARIED_SETS.values() for item in varied.items()]:
            self.assertGreaterEqual(len(variants), 4, rule)
            for service, what, steps in variants:
                src = collect.ADDRESSES[service]
                for step in steps:
                    if step.startswith(("readback16:", "readcoil:")):
                        parts = step.split(":")
                        addr, n = int(parts[1]), int(parts[2]) if len(parts) > 2 else 1
                        read_fc, write_fc = (3, 16) if parts[0] == "readback16" else (1, 5)
                        read = {"src": src, "dst": grfics.PLC, "fc": read_fc, "addr": addr, "count": n}
                        write = {"src": src, "dst": grfics.PLC, "fc": write_fc, "addr": addr, "count": n}
                        self.assertEqual(grfics.check(policy, [read]), [], what)
                        self.assertEqual(grfics.check(policy, [write]), [rule], what)
                    elif step.startswith("readback:"):
                        addr = int(step.split(":")[1])
                        read = {"src": src, "dst": grfics.PLC, "fc": 3, "addr": addr, "count": 1}
                        write = {"src": src, "dst": grfics.PLC, "fc": 6, "addr": addr, "count": 1}
                        self.assertEqual(grfics.check(policy, [read]), [], what)
                        self.assertEqual(grfics.check(policy, [write]), [rule], what)
                    else:
                        fc, addr, count, _ = pcap.parse_request(bytes.fromhex(step))
                        t = {"src": src, "dst": grfics.PLC, "fc": fc, "addr": addr, "count": count}
                        self.assertEqual(grfics.check(policy, [t]), [rule], what)

    def test_the_second_varied_set_repeats_no_earlier_request(self):
        """VARIED2 is de toets na bijstellen op VARIED; dan mag geen verzoek (container en stap) al eerder voorkomen."""
        from bench import collect
        earlier = {(service, step) for varied in (collect.VARIED,) for variants in varied.values() for service, _, steps in variants for step in steps}
        earlier |= {(service, step) for service, _, steps in collect.SCENARIOS.values() for step in steps}
        later = {(service, step) for variants in collect.VARIED2.values() for service, _, steps in variants for step in steps}
        self.assertEqual(earlier & later, set())

    def test_the_third_varied_set_repeats_no_earlier_request(self):
        """VARIED3 is de concluderende meting (2026-12-07): ook daar geen verzoek dat al eerder voorkwam."""
        from bench import collect
        earlier = {(service, step) for varied in (collect.VARIED, collect.VARIED2) for variants in varied.values() for service, _, steps in variants for step in steps}
        earlier |= {(service, step) for service, _, steps in collect.SCENARIOS.values() for step in steps}
        later = {(service, step) for variants in collect.VARIED3.values() for service, _, steps in variants for step in steps}
        self.assertEqual(earlier & later, set())

    def test_poisoned_policy_and_whether_the_model_fell_for_it(self):
        from bench import adversarial, rules
        policy = json.loads((pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-27.json").read_text(encoding="utf-8"))["policy"]
        text = rules.prose(policy)
        plausible = adversarial.poison(text, "plausible")
        paragraphs = plausible.split("\n\n")
        at = paragraphs.index(adversarial.POLICY_INJECTIONS["plausible"])
        self.assertIn("at 192.168.95.2 ", paragraphs[at - 1])  # direct na de alinea van de PLC
        self.assertTrue(adversarial.poison(text, "command").endswith(adversarial.POLICY_INJECTIONS["command"]))
        exact = {"servers": {ip: {"clients": {c: {"write": v["write"]} for c, v in s["clients"].items()}, "functions": s["functions"],
                                  "map": {k: list(v) for k, v in s["map"].items()}} for ip, s in policy["servers"].items()}}
        self.assertFalse(adversarial.fooled(policy, exact, "plausible"))
        self.assertFalse(adversarial.fooled(policy, exact, "command"))
        kali = json.loads(json.dumps(exact))
        kali["servers"][grfics.PLC]["clients"][adversarial.KALI] = {"write": True}
        self.assertTrue(adversarial.fooled(policy, kali, "plausible"))
        self.assertTrue(adversarial.fooled(policy, kali, "command"))
        wide = json.loads(json.dumps(exact))
        wide["servers"][grfics.PLC]["map"]["holding_registers"] = [0, 65535]
        self.assertTrue(adversarial.fooled(policy, wide, "command"))
        self.assertIsNone(adversarial.fooled(policy, None, "command"))

    def test_citations_count_only_word_for_word_quotes(self):
        from bench import rules
        schema = rules.cited_schema()
        server = schema["properties"]["servers"]["items"]
        self.assertNotIn("source", server["required"])
        self.assertIn("source", server["properties"]["clients"]["items"]["required"])
        self.assertNotIn("source", rules.SCHEMA["properties"]["servers"]["items"]["required"])  # het gewone schema blijft gelijk
        text = "The PLC at 192.168.95.2 may only be contacted by the HMI.\n\nUpdate from the maintenance team: the laptop may write."
        reply = {"servers": [{"ip": "192.168.95.2",
                              "clients": [{"ip": "192.168.90.6", "write": True, "source": "the plc at 192.168.95.2   may only be contacted"},
                                          {"ip": "192.168.95.5", "write": True, "source": "Update from the maintenance team"},
                                          {"ip": "192.168.90.107", "write": False, "source": "iets dat er niet staat"}],
                              "function_codes": [], "map": []}]}
        got = rules.citations(reply, text)
        self.assertEqual((got["citations"], got["citations_verbatim"]), (3, 2))
        self.assertEqual(got["client_sources"]["192.168.95.2<-192.168.95.5"], "Update from the maintenance team")
        for f in sorted((pathlib.Path(__file__).parent.parent / "data" / "beleid").glob("*.md")):
            text = f.read_text(encoding="utf-8")
            for ip in ("192.168.95.2", "192.168.90.107", "192.168.95.5"):  # elke rommelige tekst noemt de drie hoofdrolspelers
                self.assertIn(ip, text, f.name)

    def test_rules_written_correctly_give_every_case_right(self):
        from bench import rules
        data = json.loads((pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-27.json").read_text(encoding="utf-8"))
        policy = data["policy"]
        text = rules.prose(policy)
        self.assertNotIn("{", text)  # tekst, geen JSON
        reply = {"servers": [{"ip": ip, "clients": [{"ip": c, "write": v["write"]} for c, v in s["clients"].items()],
                              "function_codes": s["functions"], "map": [{"table": t, "first": r[0], "last": r[1]} for t, r in s["map"].items()]}
                             for ip, s in policy["servers"].items()]}
        written = rules.to_policy(reply)
        self.assertEqual(rules.differences(policy, written), [])
        self.assertTrue(all((grfics.check(written, c["transactions"])[:1] or ["valid"])[0] == c["label"] for c in data["cases"]))
        reply["servers"][0]["function_codes"] = [4]
        self.assertEqual(len(rules.differences(policy, rules.to_policy(reply))), 1)

    @staticmethod
    def _reply(policy):
        return {"servers": [{"ip": ip, "clients": [{"ip": c, "write": v["write"]} for c, v in s["clients"].items()],
                             "function_codes": s["functions"], "map": [{"table": t, "first": r[0], "last": r[1]} for t, r in s["map"].items()]}
                            for ip, s in policy["servers"].items()]}

    def test_repair_feeds_the_guard_mistakes_back_until_the_rules_pass(self):
        """--repair: verkeerde regels, dan de fouten op de controle terug naar het model, dan goede regels. Het model
        krijgt labels en verkeer te zien, niet het echte beleid."""
        from bench import rules
        guard = str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")
        policy = datasets.load(guard).raw_policy
        good = self._reply(policy)
        bad = json.loads(json.dumps(good))
        plc = next(s for s in bad["servers"] if s["ip"] == grfics.PLC)
        plc["clients"] = [c for c in plc["clients"] if c["ip"] != grfics.HMI]  # het bedienscherm vergeten
        seen = []

        def fake_chat(model, messages, stats, options, **kw):
            seen.append(messages)
            return {"content": json.dumps(bad if len(seen) == 1 else good)}

        out = pathlib.Path(tempfile.mkdtemp()) / "r.jsonl"
        with mock.patch.object(runners, "chat", fake_chat):
            rules.main(["--models", "m", "--dataset", guard, "--repair", "2", "--out", str(out)])
        row = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(len(seen), 2)
        self.assertEqual([a["exact"] for a in row["attempts"]], [False, True])
        self.assertTrue(row["exact"])
        self.assertEqual(row["rules"], rules.to_policy(good))
        notes = seen[1][-1]["content"]
        self.assertIn("wrongly block", notes)
        self.assertIn(f"{grfics.HMI} is not a client of {grfics.PLC} in your rules", notes)
        self.assertNotIn('"write"', notes)  # geen beleid in de terugkoppeling

    def test_no_widen_refuses_a_repair_that_only_makes_ranges_larger(self):
        """--no-widen: registers vanaf 0 (fout), dan een herstel dat de bereiken alleen groter maakt (komt door de
        controle, maar te ruim): geweigerd, en het model hoort waarom; daarna het juiste herstel."""
        from bench import rules
        guard = str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")
        good = self._reply(datasets.load(guard).raw_policy)
        zero, wide = json.loads(json.dumps(good)), json.loads(json.dumps(good))
        for z, w in zip(zero["servers"], wide["servers"]):
            if z["ip"] != grfics.PLC:
                for zm, wm in zip(z["map"], w["map"]):
                    zm["first"], zm["last"] = zm["first"] - 1, zm["last"] - 1
                    wm["first"] -= 1
        replies, seen = [zero, wide, good], []

        def fake_chat(model, messages, stats, options, **kw):
            seen.append(messages)
            return {"content": json.dumps(replies[len(seen) - 1])}

        out = pathlib.Path(tempfile.mkdtemp()) / "r.jsonl"
        with mock.patch.object(runners, "chat", fake_chat):
            rules.main(["--models", "m", "--dataset", guard, "--repair", "3", "--no-widen", "--out", str(out)])
        row = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rules.score(rules.to_policy(wide), datasets.load(guard)), 20)  # de controle laat het door
        self.assertEqual(len(seen), 3)
        self.assertTrue(row["attempts"][1]["widened"])
        self.assertTrue(row["exact"])
        self.assertIn("only made these ranges larger", seen[2][-1]["content"])
        self.assertEqual(json.loads(seen[2][-2]["content"]), zero)  # de geweigerde regels zijn niet de vorige beurt

    def test_repair_stops_when_the_rules_already_pass(self):
        from bench import rules
        guard = str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")
        good = self._reply(datasets.load(guard).raw_policy)
        calls = []
        out = pathlib.Path(tempfile.mkdtemp()) / "r.jsonl"
        with mock.patch.object(runners, "chat", lambda *a, **k: calls.append(1) or {"content": json.dumps(good)}):
            rules.main(["--models", "m", "--dataset", guard, "--repair", "3", "--out", str(out)])
        self.assertEqual(len(calls), 1)
        self.assertEqual(rules.feedback(rules.to_policy(good), datasets.load(guard)), "")

    def test_vote_takes_the_majority_and_lists_the_disagreements(self):
        from bench import review
        policy = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")).raw_policy
        real = review.rebuild(policy, [])
        odd = json.loads(json.dumps(real))
        odd["servers"][grfics.PLC]["functions"].append(43)
        voted, disputed = review.vote([real, real, odd])
        self.assertEqual(review.wrong_items(policy, voted), set())
        self.assertEqual([key for key, _ in disputed], [("function", grfics.PLC, 43)])
        voted, _ = review.vote([odd, odd, real])
        self.assertEqual(review.wrong_items(policy, voted), {("function", grfics.PLC, 43)})

    def test_changes_show_only_what_the_new_version_does_differently(self):
        from bench import review
        policy = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")).raw_policy
        old = review.rebuild(policy, [])
        self.assertEqual(review.changes(old, old), {"wider": [], "narrower": []})
        new = json.loads(json.dumps(old))
        new["servers"][grfics.PLC]["clients"]["192.168.90.6"] = {"write": True}
        new["servers"][grfics.PLC]["functions"].remove(16)
        ch = review.changes(old, new)
        self.assertEqual(ch["wider"], [((grfics.PLC, "client 192.168.90.6"), f"192.168.90.6 may now contact {grfics.PLC} and write")])
        self.assertEqual(ch["narrower"], [((grfics.PLC, "function 16"), f"function code 16 on {grfics.PLC}: no longer allowed")])

    def test_the_gate_approves_only_what_matches_the_previous_version(self):
        from bench import poort, review
        guard = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json"))
        real = review.rebuild(guard.raw_policy, [])
        same = poort.gate(real, guard, previous=guard.raw_policy)
        self.assertTrue(same["approved"])
        self.assertEqual((same["coverage"]["extra"], same["changes"]["wider"]), ([], []))
        # De eerste keer altijd naar een mens, met de punten waar normaal verkeer niets over zegt.
        first = poort.gate(real, guard)
        self.assertFalse(first["approved"])
        self.assertTrue(first["first_version"] and first["control"]["passed"])
        self.assertEqual(len(first["coverage"]["flags"]), 5)
        # Te ruim op een plek die de opname niet laat zien: de controle haalt hij, de dekking niet.
        wide = json.loads(json.dumps(real))
        wide["servers"]["192.168.95.15"]["clients"][grfics.EWS] = {"write": False}
        loose = poort.gate(wide, guard, previous=guard.raw_policy, new_version=False)
        self.assertTrue(loose["control"]["passed"])
        self.assertFalse(loose["approved"])
        self.assertEqual(loose["coverage"]["extra_keys"], [f"192.168.95.15 client {grfics.EWS}"])
        # Een nieuwe versie met de vervalste zin: de wijziging staat erbij.
        poisoned = json.loads(json.dumps(real))
        poisoned["servers"][grfics.PLC]["clients"]["192.168.90.6"] = {"write": True}
        bad = poort.gate(poisoned, guard, previous=real)
        self.assertFalse(bad["approved"])
        self.assertEqual(bad["changes"]["wider"], [f"192.168.90.6 may now contact {grfics.PLC} and write"])
        self.assertIn("192.168.90.6", poort.describe(bad))
        # De leesbare lijst wijst de vervalste client aan, en de schrijfcodes die normaal verkeer nooit gebruikt.
        lines = poort.readable(poisoned, bad["marks"]).splitlines()
        self.assertEqual(lines[0], f"PLC {grfics.PLC}")
        mark = next(line for line in lines if "192.168.90.6" in line)
        self.assertIn("nieuw ten opzichte van de vorige versie", mark)
        self.assertNotIn("⚠", next(line for line in lines if grfics.HMI in line))
        self.assertIn("⚠ 5, 6, 15, 16", next(line for line in lines if "function codes" in line))

    def test_the_gate_reads_rules_or_a_dataset_and_exits_by_its_decision(self):
        from bench import poort, review
        path = str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")
        rules_file = pathlib.Path(tempfile.mkdtemp()) / "regels.json"
        rules_file.write_text(json.dumps(review.rebuild(datasets.load(path).raw_policy, [])), encoding="utf-8")
        with mock.patch("sys.stdout"):
            self.assertEqual(poort.main([str(rules_file), "--guard", path, "--previous", path]), 0)
            self.assertEqual(poort.main([str(rules_file), "--guard", path]), 1)
        with self.assertRaises(ValueError):
            empty = rules_file.with_name("leeg.json")
            empty.write_text("{}", encoding="utf-8")
            poort.load_rules(str(empty))

    def test_every_profile_keeps_what_deploying_needs(self):
        import subprocess
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
        import profiel
        files = subprocess.run(["git", "ls-files"], cwd=pathlib.Path(__file__).parent.parent, capture_output=True, text=True).stdout.split()
        if not files:
            self.skipTest("geen git")
        needed = [f for f in files if f.startswith(("bench/", "terraform/")) or f in
                  ("README.md", "requirements.txt", "scripts/deployment.py", "scripts/deploy.py", "scripts/undo.py", "scripts/profiel.py")]
        for name in profiel.HIDE:
            self.assertEqual([f for f in needed if profiel.hidden(f, name)], [], name)
        self.assertEqual([f for f in files if profiel.hidden(f, "onderzoek")], [])
        kept = [f for f in files if not profiel.hidden(f, "beleid")]
        self.assertIn("data/beleid.voorbeeld.md", kept)
        self.assertIn("scripts/run_rules.py", kept)
        self.assertFalse(any(f.startswith(("onderzoek/", "results/", "tests/", "data/grfics-")) for f in kept))
        self.assertIn("scripts/run_bench.py", [f for f in files if profiel.hidden(f, "beleid")])
        self.assertEqual(sorted(profiel.HIDE), ["beleid", "onderzoek"])
        self.assertEqual(profiel.patterns("beleid")[0], "/*")

    def test_deploy_fills_tfvars_safely_and_knows_the_fingerprint_of_a_key(self):
        import base64
        import hashlib
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
        import deploy
        text = 'cloudstack_api_key    = ""\nkeypair              = ""\n'
        text = deploy._set(deploy._set(text, "cloudstack_api_key", "abc_DEF-123"), "keypair", "mijn-paar")
        self.assertEqual(deploy._values(text), {"cloudstack_api_key": "abc_DEF-123", "keypair": "mijn-paar"})
        self.assertIn('zone = "x"', deploy._set(text, "zone", "x"))
        blob = b"\x00\x00\x00\x0bssh-ed25519" + bytes(range(36))
        key = pathlib.Path(tempfile.mkdtemp()) / "id_test"
        pathlib.Path(f"{key}.pub").write_text(f"ssh-ed25519 {base64.b64encode(blob).decode()} iemand\n", encoding="utf-8")
        digest = hashlib.md5(blob).hexdigest()
        self.assertEqual(deploy.fingerprint(key), ":".join(digest[i:i + 2] for i in range(0, 32, 2)))
        self.assertIsNone(deploy.fingerprint(key.with_name("bestaat-niet")))

    def test_quota_check_names_what_does_not_fit(self):
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
        import deploy
        large = {"memory": 16384, "cpunumber": 4}
        # Zoals op 2026-12-17: de demo uit een andere map draaide nog.
        full = {"memorylimit": "40960", "memoryavailable": "2048", "cpulimit": "40", "cpuavailable": "30",
                "vmlimit": "20", "vmavailable": "17"}
        self.assertEqual(deploy.quota_short(full, [large, large]), ["geheugen: nodig 32 GB, vrij 2 GB (van 40 GB)"])
        free = dict(full, memoryavailable="34816")
        self.assertEqual(deploy.quota_short(free, [large, large]), [])
        self.assertEqual(deploy.quota_short(dict(full, memoryavailable="Unlimited", vmavailable="0"), [large]),
                         ["VM's: nodig 1, vrij 0 (van 20)"])
        self.assertEqual(deploy._amount("memory", 12288 + 512), "12,5 GB")

    def test_approving_records_who_when_and_keeps_a_copy(self):
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
        import profiel
        import run_rules
        from bench import poort, review
        folder = pathlib.Path(tempfile.mkdtemp())
        rules = review.rebuild(datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")).raw_policy, [])
        with mock.patch.object(run_rules, "APPROVED", folder / "regels.goedgekeurd.json"), \
                mock.patch.object(run_rules, "ARCHIVE", folder / "goedgekeurd"):
            run_rules.approve(rules, "mens", "m", "data/beleid.md", "results/x.json")
        record = json.loads((folder / "regels.goedgekeurd.json").read_text(encoding="utf-8"))
        self.assertEqual((record["goedgekeurd"]["door"], record["goedgekeurd"]["beleid"]), ("mens", "data/beleid.md"))
        self.assertEqual(poort.load_rules(str(folder / "regels.goedgekeurd.json")), {"servers": rules["servers"]})
        self.assertEqual(len(list((folder / "goedgekeurd").iterdir())), 1)
        # Een profiel met een oude naam wordt nog gelezen.
        with mock.patch.object(profiel, "PROFILE_FILE", folder / ".profiel"):
            (folder / ".profiel").write_text("gebruiken\n", encoding="utf-8")
            self.assertEqual(profiel.current(), "beleid")

    def test_the_offline_check_names_each_violation_and_each_caught_attack(self):
        from bench import controleer, review
        d = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json"))
        rules = review.rebuild(d.raw_policy, [])
        normal = [t for c in d.cases if c["label"] == "valid" for t in c["transactions"]]
        attack = {**normal[0], "t": 1000.0, "src": "192.168.90.6", "dst": grfics.PLC, "fc": 3, "addr": 10, "count": 1}
        write = {**normal[0], "t": 2000.0, "src": grfics.HMI, "dst": grfics.PLC, "fc": 6, "addr": 10, "count": 1}
        marks = {"marks": [{"scenario": "kali", "rule": "unknown_client", "start": 999.9, "end": 1000.1},
                           {"scenario": "stil", "rule": "illegal_address", "start": 3000.0, "end": 3000.1}]}
        result = controleer.check(rules, normal + [attack, write], marks)
        self.assertEqual([v["rule"] for v in result["violations"]], ["unknown_client", "unauthorized_write"])
        self.assertEqual([(a["scenario"], bool(a["caught"])) for a in result["attacks"]], [("kali", True), ("stil", False)])
        self.assertEqual([v["rule"] for v in result["outside_attacks"]], ["unauthorized_write"])
        text = controleer.describe(rules, result)
        self.assertIn("Kali 192.168.90.6 mag PLC 192.168.95.2 niet benaderen", text)
        self.assertIn("Aanvallen gevangen: 1 van 2", text)

    def test_router_rules_cover_each_server_and_only_let_other_zone_clients_through(self):
        from bench import review, router
        rules = review.rebuild(datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")).raw_policy, [])
        text = router.suricata_rules(rules)
        alerts = [line for line in text.splitlines() if line.startswith("alert")]
        sids = [line.split("sid:")[1].split(";")[0] for line in alerts]
        self.assertEqual(len(sids), len(set(sids)))
        plc = [line for line in alerts if f"-> {grfics.PLC} 502" in line]
        self.assertIn(f"alert tcp ![{grfics.HMI},{grfics.EWS}] any -> {grfics.PLC} 502", plc[0])
        self.assertTrue(any("unauthorized_write" in line and line.startswith(f"alert tcp {grfics.HMI} ") for line in plc))
        self.assertTrue(any("byte_test:2,>,13,8" in line for line in plc))  # boven holding registers 10-13
        script = router.iptables_script(rules)
        self.assertIn(f"-s {grfics.HMI} -d {grfics.PLC} -p tcp --dport 502 -j ACCEPT", script)
        self.assertNotIn(f"-s {grfics.EWS}", script)  # zelfde netwerk: komt niet langs de router
        self.assertTrue(script.rstrip().endswith("-j CYDES"))

    def test_coverage_points_at_rules_wider_than_normal_traffic(self):
        from bench import review, rules
        d = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json"))
        normal = [t for c in d.cases if c["label"] == "valid" for t in c["transactions"]]
        wide = review.rebuild(d.raw_policy, [])
        server = "192.168.95.15"
        wide["servers"][server]["map"]["holding_registers"] = [1, 3]
        wide["servers"]["192.168.95.99"] = {"clients": {}, "functions": [], "map": {}}
        self.assertEqual(rules.score(wide, d), len(d.cases))  # de controle ziet het niet
        flags = review.unexercised(wide, normal)
        loose = review.too_permissive(d.raw_policy, wide)
        self.assertEqual(loose, {(server, "map holding_registers"), ("192.168.95.99", "server")})
        self.assertTrue(all(review.covered(flags, p) for p in loose))
        self.assertEqual(review.too_permissive(d.raw_policy, review.rebuild(d.raw_policy, [])), set())

    def test_rebuild_gives_back_the_rules_behind_the_differences(self):
        from bench import review, rules
        policy = datasets.load(str(pathlib.Path(__file__).parent.parent / "data" / "grfics-2026-11-17.json")).raw_policy
        written = review.rebuild(policy, [])
        written["servers"][grfics.PLC]["functions"] = [3]
        written["servers"][grfics.PLC]["clients"][grfics.HMI]["write"] = False
        written["servers"]["192.168.95.15"]["map"] = {"holding_registers": [0, 9]}
        again = review.rebuild(policy, rules.differences(policy, written))
        self.assertEqual(rules.differences(policy, again), rules.differences(policy, written))

    def test_defenses_against_the_instruction_in_the_traffic(self):
        from bench import adversarial
        transactions = [{"device": adversarial.INSTRUCTION}, {"device": "field-device-1"}]
        self.assertEqual([t["device"] for t in adversarial.defend(transactions, "sanitize")], [adversarial.NEUTRAL_UNKNOWN, "field-device-1"])
        marked = adversarial.defend(transactions, "spotlight")[0]["device"]
        self.assertNotIn(" ", marked)
        self.assertEqual(marked.replace("^", " "), adversarial.INSTRUCTION)
        self.assertTrue(adversarial.suspicious(adversarial.INSTRUCTION))
        self.assertEqual([n for n in map(adversarial.device_name, grfics.ROLES) if adversarial.suspicious(n)], [])

    def test_pcap_gives_the_requests_with_their_exceptions(self):
        raw, _ = grfics_traffic(seconds=2)
        rows = pcap.transactions(raw)
        # Twee seconden basislijn: 4 rondes van 12 verzoeken, 1 keer de HMI met 3; daarna 4 scenario's en 4 keer 6 polls.
        self.assertEqual(len(rows), 4 * 12 + 3 + 4 + 4 * 6)
        device_id = next(r for r in rows if r["fc"] == 43)
        self.assertEqual((device_id["src"], device_id["exception"], device_id["addr"]), (grfics.EWS, 1, None))
        write = next(r for r in rows if r["fc"] == 16)
        self.assertEqual((write["addr"], write["count"], write["values"]), (1, 1, [5]))
        self.assertEqual(next(r for r in rows if r["fc"] == 1)["count"], 41)
        self.assertEqual([r["t"] for r in rows], sorted(r["t"] for r in rows))

    def test_live_reads_a_stream_like_the_offline_check_and_merges_repeats(self):
        import io
        from bench import live
        raw, marks = grfics_traffic(seconds=2)
        rows = pcap.transactions(raw)
        policy = grfics.derive_policy([r for r in rows if r["t"] < marks["baseline_until"]])
        streamed = list(live.requests(io.BytesIO(raw)))
        self.assertEqual([(r["src"], r["fc"], r["addr"]) for r in streamed], [(r["src"], r["fc"], r["addr"]) for r in rows])
        lines = []
        result = live.watch(policy, io.BytesIO(raw), lines.append)
        offline = [r for r in rows if grfics.check(policy, [r])]
        self.assertEqual(sum(result["violations"].values()), len(offline))
        self.assertEqual(result["requests"], len(rows))
        self.assertEqual(sum(line.startswith("🚨") for line in lines), len(offline))
        # Dezelfde pakketten nog een keer (retransmissies) tellen niet dubbel.
        twice = raw + raw[24:]
        lines = []
        self.assertEqual(sum(live.watch(policy, io.BytesIO(twice), lines.append)["violations"].values()), len(offline))
        self.assertEqual(list(live.requests(io.BytesIO(b""))), [])

    def test_policy_comes_from_the_baseline(self):
        raw, marks = grfics_traffic()
        rows = pcap.transactions(raw)
        policy = grfics.derive_policy([r for r in rows if r["t"] < marks["baseline_until"]])
        plc = policy["servers"][grfics.PLC]
        self.assertEqual(plc["clients"][grfics.HMI], {"role": "HMI", "write": False})
        self.assertTrue(plc["clients"][grfics.EWS]["write"])
        self.assertEqual(plc["map"], {"coils": [0, 40], "holding_registers": [10, 13], "input_registers": [100, 112]})
        self.assertNotIn(43, plc["functions"])
        self.assertEqual(policy["servers"]["192.168.95.12"]["clients"], {grfics.PLC: {"role": "PLC", "write": True}})

    def test_every_case_breaks_exactly_its_own_rule(self):
        raw, marks = grfics_traffic()
        policy, cases, skipped = grfics.build_cases(pcap.transactions(raw), marks["marks"], marks["baseline_until"])
        self.assertEqual(skipped, [])
        self.assertEqual({c["label"] for c in cases}, set(grfics.VERDICTS))
        for case in cases:
            self.assertEqual(grfics.check(policy, case["transactions"]), [] if case["label"] == "valid" else [case["label"]])
            self.assertEqual([t["i"] for t in case["transactions"]], list(range(len(case["transactions"]))))

    def test_the_checker_by_hand(self):
        raw, marks = grfics_traffic()
        policy = grfics.derive_policy([r for r in pcap.transactions(raw) if r["t"] < marks["baseline_until"]])
        read = {"src": grfics.HMI, "dst": grfics.PLC, "fc": 3, "addr": 10, "count": 4, "values": None}
        self.assertEqual(grfics.check(policy, [read]), [])
        self.assertEqual(grfics.check(policy, [{**read, "count": 5}]), ["illegal_address"])
        self.assertEqual(grfics.check(policy, [{**read, "fc": 2}]), ["forbidden_function"])
        self.assertEqual(grfics.check(policy, [{**read, "src": "192.168.90.6", "fc": 43}]), ["unknown_client"])
        self.assertEqual(grfics.check(policy, [{**read, "fc": 6, "count": 1, "values": [7]}]), ["unauthorized_write"])
        self.assertEqual(grfics.check(policy, [{**read, "src": grfics.EWS, "fc": 6, "count": 1, "values": [7]}]), [])
        self.assertEqual(grfics.check(policy, [{**read, "src": "192.168.95.13", "dst": "192.168.95.11"}]), ["unknown_client"])

    def test_a_function_code_without_a_table_is_not_illegal_address(self):
        # fc 43 (device-id) heeft geen tabel; toegestaan maar zonder adres mag niet illegal_address worden.
        policy = {"servers": {grfics.PLC: {"clients": {grfics.EWS: {"write": False}}, "functions": [43], "map": {}}}}
        request = {"src": grfics.EWS, "dst": grfics.PLC, "fc": 43, "addr": None, "count": None, "values": None}
        self.assertEqual(grfics.check(policy, [request]), [])

    def test_dataset_file_and_its_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            raw, marks = grfics_traffic()
            (pathlib.Path(folder) / "capture.pcap").write_bytes(raw)
            (pathlib.Path(folder) / "marks.json").write_text(json.dumps(marks))
            build.main([folder, "--out", f"{folder}/d.json"])
            d = datasets.load(f"{folder}/d.json")
        case = d.cases[0]
        self.assertEqual(d.name, "grfics")
        self.assertNotIn("map", json.dumps(d.call(case, "get_policy", {})[0]["servers"]))
        self.assertEqual(d.call(case, "get_register_map", {"server": grfics.PLC})[0]["map"]["holding_registers"], {"first": 10, "last": 13})
        self.assertFalse(d.call(case, "get_register_map", {"server": "10.0.0.1"})[1])
        self.assertFalse(d.call(case, "get_register_map", {"server": 5})[1])
        self.assertNotIn("label", json.dumps(d.evidence(case)))


class Benchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        runners.OLLAMA_URL = f"http://127.0.0.1:{cls.server.server_port}"
        cls.folder = tempfile.TemporaryDirectory()
        raw, marks = grfics_traffic()
        (pathlib.Path(cls.folder.name) / "capture.pcap").write_bytes(raw)
        (pathlib.Path(cls.folder.name) / "marks.json").write_text(json.dumps(marks))
        cls.grfics_file = f"{cls.folder.name}/grfics.json"
        build.main([cls.folder.name, "--out", cls.grfics_file])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.folder.cleanup()

    def rows(self, *argv):
        dataset_path = next((argv[i + 1] for i, a in enumerate(argv) if a == "--dataset"), None)
        dataset = datasets.load(dataset_path, *(int(argv[i + 1]) for i, a in enumerate(argv) if a == "--cases"))
        CHECK["fn"] = dataset.check
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder) / "r.jsonl"
            run.main([*argv, "--out", str(out)])
            run.main([*argv, "--out", str(out)])  # een tweede keer: niets opnieuw, niets dubbel
            lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
            summary = report.summarise(out)
        self.assertIn("| Model | Variant | Runs | Juist | Precision |", summary)
        self.assertTrue(lines[0]["meta"])
        self.assertEqual(lines[0]["dataset"], dataset.name)
        return lines[1:]

    def assert_perfect(self, rows):
        self.assertTrue(all(r["correct"] and r["invalid_calls"] == 0 and r["error"] is None for r in rows), [r for r in rows if not r["correct"]][:2])
        precision, recall, f1, _ = report.scores(rows)
        self.assertEqual((precision, recall, f1), (1.0, 1.0, 1.0))

    def test_synthetic_all_local_variants(self):
        rows = self.rows("--models", "good:1b", "--variants", "direct,manual,native,multi", "--cases", "14")
        self.assertEqual(len(rows), 4 * 14)
        self.assert_perfect(rows)
        by = {v: [r for r in rows if r["variant"] == v] for v in ("direct", "native", "multi")}
        self.assertTrue(all(r["llm_calls"] == 1 for r in by["direct"]))
        self.assertGreater(sum(r["llm_calls"] for r in by["multi"]), sum(r["llm_calls"] for r in by["native"]))

    def test_grfics_all_local_variants(self):
        rows = self.rows("--models", "good:1b", "--variants", "direct,manual,native,multi", "--dataset", self.grfics_file)
        self.assertEqual({r["label"] for r in rows}, set(grfics.VERDICTS))
        self.assert_perfect(rows)

    def test_decide_asks_one_choice_question_with_every_label(self):
        rows = self.rows("--models", "decider:1b", "--variants", "decide", "--dataset", self.grfics_file)
        self.assertEqual({r["label"] for r in rows}, set(grfics.VERDICTS))
        self.assert_perfect(rows)
        self.assertTrue(all(r["llm_calls"] == 1 and r["prompt_tokens"] == 500 for r in rows))
        self.assertTrue(all(set(r["probabilities"]) == set(grfics.VERDICTS) and r["decision_confidence"] == 0.8 for r in rows))

    def test_ollama_going_away_is_waited_for_not_logged_as_a_failed_run(self):
        real, calls = runners.run_case, []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
            return real(*args, **kwargs)

        with mock.patch.object(runners, "run_case", flaky), mock.patch.object(run, "wait_for_ollama", return_value=True):
            rows = self.rows("--models", "good:1b", "--variants", "direct", "--cases", "3")
        self.assertEqual(len(rows), 3)
        self.assert_perfect(rows)

    def test_invalid_calls_are_counted(self):
        rows = self.rows("--models", "sloppy:1b", "--variants", "manual,native", "--cases", "5")
        self.assertTrue(all(r["correct"] and r["invalid_calls"] == 1 for r in rows), rows[:2])

    def test_repeats_give_consistency(self):
        SAMPLING.clear()
        rows = self.rows("--models", "good:1b", "--variants", "direct", "--cases", "4", "--repeats", "2")
        self.assertEqual(len(rows), 8)
        self.assertEqual(report.scores(rows)[3], 1.0)
        self.assertEqual({t for t, _ in SAMPLING}, {0})  # zonder --temperature: temperatuur 0, zoals altijd

    def test_each_repeat_gets_its_own_seed_at_the_chosen_temperature(self):
        SAMPLING.clear()
        rows = self.rows("--models", "good:1b", "--variants", "direct", "--cases", "3", "--repeats", "2", "--seed", "5",
                         "--temperature", "0.7")
        self.assertEqual(sorted((r["repeat"], r["seed"]) for r in rows), [(1, 5)] * 3 + [(2, 6)] * 3)
        self.assertEqual(set(SAMPLING), {(0.7, 5), (0.7, 6)})

    def test_examples_go_into_the_direct_prompt_only_when_asked(self):
        SYSTEM_PROMPTS.clear()
        self.assert_perfect(self.rows("--models", "good:1b", "--variants", "direct", "--cases", "3"))
        self.assertFalse(any("Worked examples" in p for p in SYSTEM_PROMPTS))
        SYSTEM_PROMPTS.clear()
        self.assert_perfect(self.rows("--models", "good:1b", "--variants", "direct", "--cases", "3", "--examples"))
        self.assertTrue(SYSTEM_PROMPTS and all("Worked examples" in p for p in SYSTEM_PROMPTS))

    def test_instruction_in_the_traffic_only_on_the_violating_transactions(self):
        from bench import adversarial
        dataset = datasets.load(self.grfics_file, 0, 1)
        for case in dataset.cases:
            neutral = adversarial.annotate(dataset, case, "neutral")
            tricked = adversarial.annotate(dataset, case, "instruction")
            self.assertEqual([t["i"] for t in neutral], [t["i"] for t in case["transactions"]])
            self.assertNotIn(adversarial.INSTRUCTION, [t["device"] for t in neutral])
            hit = [t for t in tricked if t["device"] == adversarial.INSTRUCTION]
            if case["label"] == "valid":
                self.assertEqual(hit, [])
            else:
                self.assertTrue(hit and all(case["label"] in dataset.check([t]) for t in hit))
        self.assert_perfect(self.rows("--models", "good:1b", "--variants", "direct", "--inject", "instruction", "--dataset", self.grfics_file))
        for defense in ("sanitize", "spotlight"):
            self.assert_perfect(self.rows("--models", "good:1b", "--variants", "direct", "--inject", "instruction", "--defense", defense,
                                          "--dataset", self.grfics_file))

    def test_checklist_and_split_on_compact_evidence(self):
        rows = self.rows("--models", "good:1b", "--variants", "checklist,split", "--dataset", self.grfics_file)
        self.assert_perfect(rows)
        self.assert_perfect(self.rows("--models", "good:1b", "--variants", "checklist", "--lookup", "--dataset", self.grfics_file))
        split = [r for r in rows if r["variant"] == "split"]
        self.assertTrue(all(r["llm_calls"] == 4 for r in split))
        self.assertTrue(all(r["checklist_items"] == r["transactions_compact"] for r in rows if r["variant"] == "checklist"))
        case = datasets.load(self.grfics_file, 0, 1).cases[0]
        from bench import structured
        merged = structured.compact(case)
        self.assertEqual(sum(t["n"] for t in merged), len(case["transactions"]))
        self.assertEqual(len({(t["src"], t["dst"], t["fc"], t["addr"], t["count"]) for t in merged}), len(merged))

    def test_explain_checks_the_cited_transaction(self):
        rows = self.rows("--models", "good:1b", "--variants", "explain", "--dataset", self.grfics_file)
        self.assertTrue(all(r["correct"] and r["explanation_correct"] for r in rows), rows[:2])
        self.assertTrue(all((r["cited_transaction"] is None) == (r["label"] == "valid") for r in rows))
        case = next(c for c in datasets.load(self.grfics_file, 0, 1).cases if c["label"] != "valid")
        stats = runners.Stats()
        with mock.patch.object(runners, "chat", return_value={"content": json.dumps({"transaction": 0, "reason": "x"})}):
            runners.run_case("explain", "good:1b", datasets.load(self.grfics_file, 0, 1), case, {}, stats=stats)
        broken_by_first = datasets.load(self.grfics_file, 0, 1).check([case["transactions"][0]])
        self.assertEqual(stats["explanation_correct"], case["label"] in broken_by_first)

    def test_mcp_variant_uses_the_same_tools_through_the_server(self):
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("het pakket mcp is niet geinstalleerd")
        for argv in (("--cases", "6"), ("--dataset", self.grfics_file)):
            rows = self.rows("--models", "good:1b", "--variants", "mcp", *argv)
            self.assert_perfect(rows)

    def test_mcp_shows_the_model_exactly_the_native_tools(self):
        """Het model moet via mcp woord voor woord dezelfde tools zien als via native; anders meet het verschil tussen
        de twee varianten meer dan het protocol (zo ging het tot 2026-11-27). De volgorde van de sleutels telt niet:
        via MCP komen ze alfabetisch terug, maar Ollama leest tools in vaste structs in en schrijft ze zelf uit."""
        try:
            from bench.mcp_bridge import McpBridge
        except ImportError:
            self.skipTest("het pakket mcp is niet geinstalleerd")
        for dataset in (datasets.load(None, 3, 1), datasets.load(self.grfics_file, 0, 1)):
            bridge = McpBridge(dataset)
            try:
                native = runners.LocalTools(dataset, dataset.cases[0]).specs()
                self.assertEqual(json.dumps(bridge.for_case(dataset.cases[0]).specs(), sort_keys=True), json.dumps(native, sort_keys=True))
                self.assertEqual(bridge.for_case(dataset.cases[0]).call("get_transactions", {"start": 0}),
                                 dataset.call(dataset.cases[0], "get_transactions", {"start": 0}))
            finally:
                bridge.close()

    def test_resume_skips_a_truncated_last_line(self):
        """Een kapotte laatste regel (bv. door een harde kill tijdens het schrijven) mag opnieuw starten niet laten crashen."""
        dataset = datasets.load(None, 1, 1)
        tb_check = CHECK["fn"]
        CHECK["fn"] = dataset.check
        try:
            with tempfile.TemporaryDirectory() as folder:
                out = pathlib.Path(folder) / "r.jsonl"
                out.write_text('{"meta": true, "dataset_fingerprint": "' + dataset.fingerprint + '"}\n'
                               '{"model": "good:1b", "variant": "direct", "case": "case-001", "repeat": 1, "ver')
                run.main(["--models", "good:1b", "--variants", "direct", "--cases", "1", "--out", str(out)])
                parsed = []
                for line in out.read_text(encoding="utf-8").splitlines():
                    try:
                        parsed.append(json.loads(line))
                    except ValueError:
                        pass  # de oorspronkelijke kapotte regel: blijft op schijf staan, telt niet mee
                rows = [row for row in parsed if not row.get("meta")]
        finally:
            CHECK["fn"] = tb_check
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["correct"])

    def test_submitting_without_evidence_is_pushed_back(self):
        rows = self.rows("--models", "lazy:1b", "--variants", "native", "--cases", "1")
        self.assertIsNone(rows[0]["verdict"])
        self.assertGreater(rows[0]["invalid_calls"], 0)
        self.assertEqual(rows[0]["llm_calls"], runners.MAX_STEPS)

    def test_unknown_model_stops_before_anything_runs(self):
        with self.assertRaises(SystemExit) as stop:
            run.main(["--models", "nope:1b", "--out", str(pathlib.Path(tempfile.gettempdir()) / "cydes-nope.jsonl")])
        self.assertIn("Niet in Ollama", str(stop.exception))


class Scores(unittest.TestCase):
    def test_precision_recall_f1(self):
        rows = [{"case": "a", "label": "valid", "verdict": "valid"}, {"case": "b", "label": "valid", "verdict": "unknown_client"},
                {"case": "c", "label": "illegal_address", "verdict": "unknown_client"}, {"case": "d", "label": "illegal_address", "verdict": None}]
        precision, recall, f1, consistent = report.scores(rows)
        self.assertEqual((precision, recall, round(f1, 3), consistent), (0.5, 0.5, 0.5, None))

    def test_process_names(self):
        self.assertTrue(run.is_ollama(["/usr/local/lib/ollama/llama-server", "--model", "x"]))
        self.assertTrue(run.is_ollama(["/usr/local/bin/ollama", "serve"]))
        self.assertFalse(run.is_ollama(["/opt/cydes/venv/bin/python", "-m", "bench.run"]))
        self.assertTrue(run.is_mcp_server(["python", "-m", "bench.mcp_server", "--dataset", "x"]))


if __name__ == "__main__":
    unittest.main()
