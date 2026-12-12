"""De goedgekeurde regels naar de router van GRFICSv3 (2026-12-12): Suricata-regels die alarm slaan, en optioneel
iptables die blokkeren.

De router van GRFICSv3 zit tussen de DMZ (192.168.90.0/24) en het ICS-netwerk (192.168.95.0/24), met Suricata 7 op de
DMZ-kant. Hij ziet dus alleen verkeer tussen die twee, zoals de HMI en de Kali naar de PLC; het werkstation, de PLC en
de veldapparaten praten binnen het ICS-netwerk buiten hem om. Voor dat verkeer is de controle van bench/controleer.py.

Suricata (alarm, blokkeert niets), per server in de regels:
  unknown_client      een verzoek op poort 502 van een client die niet in de regels staat
  forbidden_function  een function code die niet in de lijst staat
  unauthorized_write  een schrijfcode van een client zonder schrijfrecht
  illegal_address     een beginadres buiten de registermap. Een verzoek dat binnen begint en over de rand loopt, ziet
                      Suricata niet: dat vraagt rekenen met het aantal registers. bench/controleer.py ziet het wel.
iptables (blokkeert, alleen na een extra ja): op de router alleen de clients uit het andere netwerk die in de regels
staan op poort 502 doorlaten, de rest naar LOGDROP (het logboek van de router). In een eigen keten CYDES, zodat hij er
in één keer weer af kan; het webscherm van de router kan hem overschrijven.

    python -m bench.router data/regels.goedgekeurd.json            # de Suricata-regels
    python -m bench.router data/regels.goedgekeurd.json --iptables # de iptables-opdrachten

Alleen de standaardbibliotheek."""
import argparse
import ipaddress
import sys

from . import grfics
from .poort import load_rules

SID = 4210001  # eigen bereik, buiten dat van Suricata en GRFICS
ZONES = [ipaddress.ip_network("192.168.90.0/24"), ipaddress.ip_network("192.168.95.0/24")]
MODBUS = 'flow:to_server,established; content:"|00 00|"; offset:2; depth:2;'  # een Modbus/TCP-verzoek (protocol-id 0)


def _codes(codes):
    return "".join(f"\\x{c:02x}" for c in sorted(codes))


def _group(ips):
    return ips[0] if len(ips) == 1 else "[" + ",".join(ips) + "]"


def suricata_rules(rules):
    """De regels als Suricata-regels (alert): één regel per soort overtreding per server."""
    out, sid = [f"# CYDES: gemaakt uit goedgekeurde regels (bench/router.py). Alarm, geen blokkade."], SID

    def add(src, dst, test, kind, text):
        nonlocal sid
        out.append(f'alert tcp {src} any -> {dst} 502 (msg:"CYDES {kind}: {text}"; {MODBUS} {test}classtype:policy-violation; '
                   f"sid:{sid}; rev:1;)")
        sid += 1

    for ip, s in sorted(rules["servers"].items()):
        clients = sorted(s["clients"])
        add(f"!{_group(clients)}" if clients else "any", ip, "", "unknown_client", f"client niet toegestaan naar {ip}")
        if not clients:
            continue
        allowed = {int(f) for f in s["functions"]}
        add(_group(clients), ip, f'pcre:"/^[\\s\\S]{{7}}[^{_codes(allowed)}]/"; ', "forbidden_function",
            f"function code niet toegestaan op {ip}")
        readers = sorted(c for c, v in s["clients"].items() if not v["write"])
        if readers:
            add(_group(readers), ip, f'pcre:"/^[\\s\\S]{{7}}[{_codes(grfics.WRITE_CODES)}]/"; ', "unauthorized_write",
                f"schrijven zonder toestemming naar {ip}")
        for fc in sorted(allowed):
            table = grfics.TABLES.get(fc)
            if not table or fc == 23:  # fc 23 heeft twee bereiken in één verzoek
                continue
            span = s["map"].get(table)
            code = f'pcre:"/^[\\s\\S]{{7}}\\x{fc:02x}/"; '
            if span is None:
                add(_group(clients), ip, code, "illegal_address", f"geen {table} toegestaan op {ip}")
                continue
            lo, hi = int(span[0]), int(span[1])
            if lo > 0:
                add(_group(clients), ip, code + f"byte_test:2,<,{lo},8; ", "illegal_address", f"fc {fc} onder {table} {lo} op {ip}")
            if hi < 65535:
                add(_group(clients), ip, code + f"byte_test:2,>,{hi},8; ", "illegal_address", f"fc {fc} boven {table} {hi} op {ip}")
    return "\n".join(out) + "\n"


def _zone(ip):
    address = ipaddress.ip_address(ip)
    return next((z for z in ZONES if address in z), None)


def iptables_script(rules):
    """Een sh-script voor in de router: de keten CYDES, en de sprong ernaartoe in FORWARD. Mag vaker draaien."""
    lines = ["set -e", "iptables -N CYDES 2>/dev/null || true", "iptables -F CYDES"]
    for ip, s in sorted(rules["servers"].items()):
        for client in sorted(s["clients"]):
            if _zone(client) != _zone(ip):  # alleen verkeer tussen de netwerken komt langs de router
                lines.append(f"iptables -A CYDES -s {client} -d {ip} -p tcp --dport 502 -j ACCEPT")
        lines.append(f"iptables -A CYDES -d {ip} -p tcp --dport 502 -j LOGDROP")
    # Na de regels voor bestaande verbindingen (1 en 2), voor de regel die alles doorlaat.
    lines.append("iptables -C FORWARD -p tcp --dport 502 -j CYDES 2>/dev/null || iptables -I FORWARD 3 -p tcp --dport 502 -j CYDES")
    return "\n".join(lines) + "\n"


IPTABLES_UNDO = ("iptables -D FORWARD -p tcp --dport 502 -j CYDES 2>/dev/null || true\n"
                 "iptables -F CYDES 2>/dev/null || true\niptables -X CYDES 2>/dev/null || true\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("rules", help="de goedgekeurde regels")
    parser.add_argument("--iptables", action="store_true", help="de iptables-opdrachten in plaats van de Suricata-regels")
    args = parser.parse_args(argv)
    rules = load_rules(args.rules)
    # Als bytes: anders maakt Windows er \r\n van, en dan stopt sh in de router al bij de eerste regel.
    sys.stdout.buffer.write((iptables_script(rules) if args.iptables else suricata_rules(rules)).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
