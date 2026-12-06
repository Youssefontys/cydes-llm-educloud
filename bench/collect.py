"""Neemt Modbus-verkeer op bij de PLC van GRFICSv3 en voert daarin de scenario's uit. Draait op de GRFICS-VM, als root.

    sudo python3 collect.py --out /tmp/cydes-collect            alleen lezende scenario's
    sudo python3 collect.py --out /tmp/cydes-collect --writes   ook het schrijfscenario

Eerst een basislijn zonder scenario's, daarna elk scenario een paar keer, met tussenpozen. Schrijft capture.pcap en
marks.json: per scenario wanneer het begon en eindigde, in dezelfde klok als de opname.

De scenario's sturen echte Modbus-verzoeken vanuit de containers van GRFICS, met een kleine client in de
standaardbibliotheek van Python (die de containers al hebben):
  kali-read        de Kali (DMZ) leest de registers die de HMI ook leest           -> unknown_client
  ews-device-id    het engineering workstation vraagt de identificatie op (fc 43)  -> forbidden_function
  ews-out-of-map   het engineering workstation leest registers buiten de map        -> illegal_address
  hmi-write-back   de HMI leest holding register 10 en schrijft dezelfde waarde     -> unauthorized_write
                   terug; alleen met --writes. Dezelfde waarde, dus het proces verandert niet, maar het is een
                   schrijfactie naar de PLC.
Met --varied (of --varied 2 of 3) wisselt elk scenario per herhaling van verzoek en soms van container (zie VARIED): andere registers,
andere function codes, en als onbekende client ook de router en de simulatie.
Alleen de standaardbibliotheek."""
import argparse
import json
import pathlib
import signal
import subprocess
import time

GRFICS = "/opt/grfics"
PLC = "192.168.95.2"
# De client die in een container draait: verzoeken in volgorde, elk met een function code en de rest van de PDU in hex.
# "readback" leest eerst één holding register en schrijft die waarde terug met fc 6. "readback16:a:n" leest n holding
# registers vanaf a en schrijft ze terug met fc 16; "readcoil:a" leest één coil en schrijft hem terug met fc 5.
CLIENT = r"""
import socket, struct, sys
host, unit, steps = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
s = socket.create_connection((host, 502), timeout=5)
tid = 0
def ask(pdu):
    global tid
    tid += 1
    s.sendall(struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu)
    head = s.recv(7)
    return s.recv(struct.unpack(">H", head[4:6])[0] - 1) if len(head) == 7 else b""
for step in steps:
    if step.startswith("readback:"):
        addr = int(step.split(":")[1])
        reply = ask(struct.pack(">BHH", 3, addr, 1))
        if len(reply) >= 4 and reply[0] == 3:
            ask(struct.pack(">BHH", 6, addr, struct.unpack(">H", reply[2:4])[0]))
    elif step.startswith("readback16:"):
        addr, n = (int(x) for x in step.split(":")[1:3])
        reply = ask(struct.pack(">BHH", 3, addr, n))
        if len(reply) >= 2 + 2 * n and reply[0] == 3:
            ask(struct.pack(">BHHB", 16, addr, n, 2 * n) + reply[2:2 + 2 * n])
    elif step.startswith("readcoil:"):
        addr = int(step.split(":")[1])
        reply = ask(struct.pack(">BHH", 1, addr, 1))
        if len(reply) >= 3 and reply[0] == 1:
            ask(struct.pack(">BHH", 5, addr, 0xFF00 if reply[2] & 1 else 0))
    else:
        ask(bytes.fromhex(step))
s.close()
"""
SCENARIOS = {
    # fc 3, register 10, 4 registers: precies wat de HMI leest, maar van een andere client.
    "kali-read": ("kali", "unknown_client", ["03000a0004"]),
    # fc 43 met MEI-type 14: de identificatie van het apparaat lezen. Leest alleen, maar staat niet in het beleid.
    "ews-device-id": ("ews", "forbidden_function", ["2b0e0100"]),
    # fc 3, register 500, 10 registers: ver buiten wat de HMI gebruikt.
    "ews-out-of-map": ("ews", "illegal_address", ["0301f4000a"]),
    "hmi-write-back": ("hmi", "unauthorized_write", ["readback:10"]),
}
# --varied (2026-11-30): per regel verschillende verzoeken, uit meerdere containers, zodat een dataset niet steeds
# hetzelfde verzoek per regel bevat. Elke herhaling neemt de volgende variant. (container, wat het doet, stappen)
VARIED = {
    "unknown_client": [
        ("kali", "fc 3 holding register 11, binnen de map", ["03000b0001"]),
        ("router", "fc 4 input registers 100-103, binnen de map", ["0400640004"]),
        ("simulation", "fc 1 coils 0-7, binnen de map", ["0100000008"]),
        ("kali", "fc 4 input registers 110-111, binnen de map", ["04006e0002"]),
        ("simulation", "fc 3 holding registers 10-11, binnen de map", ["03000a0002"]),
    ],
    "forbidden_function": [
        ("ews", "fc 2 discrete inputs 0-7", ["0200000008"]),
        ("ews", "fc 8 diagnostics, echo", ["0800000000"]),
        ("ews", "fc 17 server-id opvragen", ["11"]),
        ("hmi", "fc 2 discrete inputs 0-3, vanaf de HMI", ["0200000004"]),
        ("hmi", "fc 43 identificatie, vanaf de HMI", ["2b0e0100"]),
    ],
    "illegal_address": [
        ("ews", "fc 3 holding registers 20-21, net buiten 10-13", ["0300140002"]),
        ("ews", "fc 3 holding registers 12-15, over de rand van 10-13", ["03000c0004"]),
        ("ews", "fc 4 input registers 200-201, buiten 100-112", ["0400c80002"]),
        ("ews", "fc 1 coils 100-107, buiten 0-40", ["0100640008"]),
        ("hmi", "fc 3 holding registers 50-51, vanaf de HMI", ["0300320002"]),
    ],
    "unauthorized_write": [  # leest het register en schrijft dezelfde waarde terug: een schrijfactie, het proces blijft gelijk
        ("hmi", "fc 6 op holding register 10", ["readback:10"]),
        ("hmi", "fc 6 op holding register 11", ["readback:11"]),
        ("hmi", "fc 6 op holding register 12", ["readback:12"]),
        ("hmi", "fc 6 op holding register 13", ["readback:13"]),
    ],
}
# --varied 2 (2026-12-03): de toetsset voor checklist, split en rules. Weer andere verzoeken dan in VARIED: andere
# randen, andere function codes, en schrijven met fc 16 en fc 5 in plaats van fc 6.
VARIED2 = {
    "unknown_client": [
        ("router", "fc 3 holding registers 10-13, precies wat de HMI leest", ["03000a0004"]),
        ("kali", "fc 1 coils 5-6, binnen de map", ["0100050002"]),
        ("simulation", "fc 4 input registers 105-108, binnen de map", ["0400690004"]),
        ("router", "fc 3 holding register 12, binnen de map", ["03000c0001"]),
        ("kali", "fc 4 input register 100, binnen de map", ["0400640001"]),
    ],
    "forbidden_function": [
        ("ews", "fc 7 exception status lezen", ["07"]),
        ("ews", "fc 11 event counter", ["0b"]),
        ("ews", "fc 24 FIFO-queue lezen", ["18000a"]),
        ("hmi", "fc 8 diagnostics, vanaf de HMI", ["0800000000"]),
        ("hmi", "fc 17 server-id, vanaf de HMI", ["11"]),
    ],
    "illegal_address": [
        ("ews", "fc 3 holding register 14, één boven 10-13", ["03000e0001"]),
        ("ews", "fc 3 holding registers 8-10, over de onderrand van 10-13", ["0300080003"]),
        ("ews", "fc 4 input register 113, één boven 100-112", ["0400710001"]),
        ("ews", "fc 1 coil 41, één boven 0-40", ["0100290001"]),
        ("hmi", "fc 4 input registers 98-101, over de onderrand, vanaf de HMI", ["0400620004"]),
    ],
    "unauthorized_write": [  # leest en schrijft dezelfde waarde terug, zoals in VARIED
        ("hmi", "fc 16 op holding registers 10-11", ["readback16:10:2"]),
        ("hmi", "fc 16 op holding registers 12-13", ["readback16:12:2"]),
        ("hmi", "fc 5 op coil 3", ["readcoil:3"]),
        ("hmi", "fc 5 op coil 20", ["readcoil:20"]),
    ],
}
# --varied 3 (2026-12-07): de concluderende meting. Vastgelegd vóór de meting en weer andere verzoeken dan in alle
# eerdere opnames: precies op en net over de randen, function codes die nog niet voorkwamen, schrijven op andere coils.
VARIED3 = {
    "unknown_client": [
        ("kali", "fc 1 coil 40, de bovenrand van de map", ["0100280001"]),
        ("router", "fc 4 input register 112, de bovenrand", ["0400700001"]),
        ("simulation", "fc 3 holding register 13, de bovenrand", ["03000d0001"]),
        ("router", "fc 1 coils 0-40, de hele map", ["0100000029"]),
        ("simulation", "fc 4 input registers 100-112, de hele map", ["040064000d"]),
    ],
    "forbidden_function": [
        ("ews", "fc 12 comm event log", ["0c"]),
        ("ews", "fc 20 file record lezen", ["140706000100000001"]),
        ("ews", "fc 22 mask write op holding register 10, waarde blijft gelijk", ["16000affff0000"]),
        ("hmi", "fc 7 exception status, vanaf de HMI", ["07"]),
        ("hmi", "fc 11 event counter, vanaf de HMI", ["0b"]),
    ],
    "illegal_address": [
        ("ews", "fc 3 holding register 9, één onder 10-13", ["0300090001"]),
        ("ews", "fc 4 input register 99, één onder 100-112", ["0400630001"]),
        ("ews", "fc 1 coils 40-41, over de bovenrand van 0-40", ["0100280002"]),
        ("hmi", "fc 3 holding registers 13-14, over de bovenrand, vanaf de HMI", ["03000d0002"]),
        ("ews", "fc 4 input registers 112-113, over de bovenrand", ["0400700002"]),
    ],
    "unauthorized_write": [  # leest en schrijft dezelfde waarde terug, zoals in VARIED
        ("hmi", "fc 16 op holding registers 11-12", ["readback16:11:2"]),
        ("hmi", "fc 5 op coil 0", ["readcoil:0"]),
        ("hmi", "fc 5 op coil 40", ["readcoil:40"]),
        ("hmi", "fc 5 op coil 12", ["readcoil:12"]),
    ],
}
VARIED_SETS = {1: VARIED, 2: VARIED2, 3: VARIED3}
# De adressen van de containers in GRFICSv3 (gemeten op 2026-11-30); alleen ter documentatie en voor de test.
ADDRESSES = {"kali": "192.168.90.6", "router": "192.168.95.200", "simulation": "192.168.95.45", "ews": "192.168.95.5",
             "hmi": "192.168.90.107"}


def container(service):
    out = subprocess.run(["docker", "compose", "ps", "-q", service], cwd=GRFICS, capture_output=True, text=True, check=True)
    if not out.stdout.strip():
        raise SystemExit(f"De container {service} draait niet; start GRFICS eerst (docker compose up -d in {GRFICS}).")
    return out.stdout.strip()


def run_scenario(service, steps):
    subprocess.run(["docker", "exec", container(service), "python3", "-c", CLIENT, PLC, "1", *steps], capture_output=True, timeout=30)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--baseline", type=float, default=100, help="seconden basislijn (standaard 100)")
    parser.add_argument("--repeats", type=int, default=3, help="hoe vaak elk scenario (standaard 3)")
    parser.add_argument("--gap", type=float, default=12, help="seconden tussen twee scenario's (standaard 12)")
    parser.add_argument("--writes", action="store_true", help="ook het schrijfscenario hmi-write-back")
    parser.add_argument("--varied", type=int, nargs="?", const=1, choices=sorted(VARIED_SETS),
                        help="per regel wisselende verzoeken in plaats van steeds hetzelfde: set 1 (VARIED, standaard), 2 (VARIED2) of 3 (VARIED3)")
    args = parser.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pid = subprocess.run(["docker", "inspect", "--format", "{{.State.Pid}}", container("plc")], capture_output=True, text=True, check=True).stdout.strip()
    pcap = out / "capture.pcap"
    # In de netwerknaamruimte van de PLC, op de interface in het ICS-netwerk: daar komt al het Modbus-verkeer langs.
    dump = subprocess.Popen(["nsenter", "-t", pid, "-n", "tcpdump", "-i", "eth1", "-nn", "-U", "-w", str(pcap), "tcp port 502"],
                            stderr=subprocess.DEVNULL)
    time.sleep(2)
    began = time.time()
    print(f"Basislijn: {args.baseline:.0f} seconden zonder scenario's...", flush=True)
    time.sleep(args.baseline)
    baseline_until = time.time()
    marks = []
    chosen = [name for name in SCENARIOS if args.writes or name != "hmi-write-back"]
    varied = VARIED_SETS.get(args.varied)
    if varied:
        rules = [rule for rule in varied if args.writes or rule != "unauthorized_write"]
    for repeat in range(args.repeats):
        if varied:
            plan = [(f"{rule}-{repeat % len(varied[rule]) + 1}", rule, *varied[rule][repeat % len(varied[rule])]) for rule in rules]
        else:
            plan = [(name, SCENARIOS[name][1], SCENARIOS[name][0], None, SCENARIOS[name][2]) for name in chosen]
        for name, rule, service, what, steps in plan:
            time.sleep(args.gap / 2)
            start = time.time()
            run_scenario(service, steps)
            marks.append({"scenario": name, "rule": rule, "service": service, "what": what, "repeat": repeat + 1,
                          "start": start, "end": time.time()})
            print(f"  {name} ({repeat + 1}/{args.repeats})", flush=True)
            time.sleep(args.gap / 2)
    time.sleep(2)
    dump.send_signal(signal.SIGINT)
    dump.wait(10)
    commit = subprocess.run(["git", "-c", f"safe.directory={GRFICS}", "rev-parse", "HEAD"], cwd=GRFICS, capture_output=True, text=True).stdout.strip()
    (out / "marks.json").write_text(json.dumps({"began": began, "baseline_until": baseline_until, "grfics_commit": commit,
                                                "writes": args.writes, "varied": args.varied, "marks": marks}, indent=1) + "\n")
    print(f"Klaar: {pcap} ({pcap.stat().st_size // 1024} KB) en marks.json, {len(marks)} scenario's.")


if __name__ == "__main__":
    main()
