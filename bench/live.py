"""Live meekijken (2026-12-12): de goedgekeurde regels op het verkeer van de PLC terwijl het binnenkomt.

Leest een doorlopende pcap-stroom (tcpdump -U -w -) en controleert elk Modbus-verzoek met dezelfde regels als de poort
en de offline controle (grfics.check). Er zit geen AI in: geen tokens en geen contextvenster, dus het houdt het verkeer
gewoon bij. Een overtreding verschijnt meteen; herhaalt dezelfde overtreding zich binnen REPEAT seconden, dan telt het
programma hem en meldt het aantal bij het volgende overzicht (elke HEARTBEAT seconden), zodat een aanvaller die blijft
proberen het scherm niet volspamt.

Op de GRFICS-VM, in de netwerknaamruimte van de PLC, ziet tcpdump al het Modbus-verkeer van de PLC, ook binnen het
ICS-netwerk. Zo start scripts/deployment.py beleid (keuze live) het; met de hand:

    ssh -p 2222 ubuntu@<adres> "sudo nsenter -t \\$(sudo docker inspect -f '{{.State.Pid}}' plc) -n tcpdump -i eth1 -nn -U -w - 'tcp port 502' 2>/dev/null" \\
        | python -m bench.live --regels data/regels.goedgekeurd.json

Alleen de standaardbibliotheek."""
import argparse
import collections
import datetime
import struct
import sys
import time

from . import grfics, pcap
from .controleer import NAMES, _who, reason
from .poort import load_rules

REPEAT = 10.0
HEARTBEAT = 30.0


def _read(stream, size):
    data = b""
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def requests(stream):
    """De Modbus-verzoeken uit een pcap-stroom, zodra ze binnenkomen."""
    head = _read(stream, 24)
    if head is None:
        return
    endian, nano, linktype = pcap.header(head)
    seen = collections.OrderedDict()  # herhaalde segmenten (retransmissies), begrensd
    while True:
        record = _read(stream, 16)
        if record is None:
            return
        sec, frac, caplen, _ = struct.unpack(endian + "IIII", record)
        frame = _read(stream, caplen)
        if frame is None:
            return
        found = pcap.segment(linktype, frame)
        if not found:
            continue
        src, sport, dst, dport, seq, payload = found
        key = (src, sport, dst, dport, seq)
        if key in seen:
            continue
        seen[key] = True
        if len(seen) > 10000:
            seen.popitem(last=False)
        if dport != 502:
            continue
        for _, unit, pdu in pcap.frames(payload):
            if pdu:
                fc, addr, count, values = pcap.parse_request(pdu)
                yield {"t": sec + frac / (1e9 if nano else 1e6), "src": src, "dst": dst, "unit": unit, "fc": fc,
                       "addr": addr, "count": count, "values": values, "exception": None}


def watch(rules, stream, out=print, seconds=None, clock=time.monotonic):
    """Controleer de stroom tot hij stopt, na seconds, of bij Ctrl+C. Geeft een telling terug. Herhalingen tellen op de
    tijd in het verkeer, zodat een afgespeelde opname hetzelfde laat zien als live; het overzicht op de klok."""
    total, broken, last_shown, quiet = 0, collections.Counter(), {}, collections.Counter()
    started = last_beat = clock()
    try:
        for t in requests(stream):
            total += 1
            rule = (grfics.check(rules, [t]) or [None])[0]
            if rule:
                broken[rule] += 1
                key = (t["src"], t["dst"], t["fc"], rule)
                if t["t"] - last_shown.get(key, t["t"] - REPEAT) >= REPEAT:
                    last_shown[key] = t["t"]
                    when = datetime.datetime.fromtimestamp(t["t"]).strftime("%H:%M:%S")
                    out(f"🚨 {when}  {_who(t['src'])} → {_who(t['dst'])}, fc {t['fc']}   {NAMES[rule]}: {reason(rules, t, rule)}")
                else:
                    quiet[key] += 1
            now = clock()
            if now - last_beat >= HEARTBEAT:
                last_beat = now
                again = sum(quiet.values())
                out(f"   {total} verzoeken, {sum(broken.values())} overtredingen"
                    + (f" ({again} herhalingen niet getoond)" if again else ""))
                quiet.clear()
            if seconds is not None and now - started >= seconds:
                break
    except KeyboardInterrupt:
        pass
    return {"requests": total, "violations": dict(broken)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--regels", default="data/regels.goedgekeurd.json", help="de goedgekeurde regels")
    parser.add_argument("--seconds", type=float, help="stop na zoveel seconden (zonder: tot de stroom stopt of Ctrl+C)")
    args = parser.parse_args(argv)
    rules = load_rules(args.regels)
    print("👀 Live meekijken bij de PLC. Ctrl+C stopt.", flush=True)
    result = watch(rules, sys.stdin.buffer, lambda line: print(f"   {line}", flush=True), args.seconds)
    broken = sum(result["violations"].values())
    print(f"   {'⚠️ ' if broken else '✅'} Gestopt: {result['requests']} verzoeken gecontroleerd, {broken} overtredingen")
    return 1 if result["violations"] else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
