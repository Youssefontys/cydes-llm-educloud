"""Hulp bij het nalezen van regels die een model schreef (2026-12-04, keten13). Geen model nodig.

  vote        meerdere regelsets voor hetzelfde beleid (andere runs of andere modellen): per onderdeel wat de
              meerderheid zegt, en de onderdelen waar ze het niet over eens zijn. Die laatste leest een mens na, in
              plaats van de hele lijst.
  unexercised wat de regels toestaan maar in normaal verkeer nooit gebeurt: een server, client, schrijfrecht,
              function code of stuk registermap zonder verkeer. De controle op een opname kan zo'n te ruime regel
              niet zien; deze lijst wijst hem aan voor een mens.
  widened     registerbereiken die een herstel alleen groter maakte (2026-12-06): zo kwam de 9B een keer door de
              controle met te ruime regels. bench.rules --no-widen weigert zo'n herstel.
  changes     wat een nieuwe versie van de regels anders doet dan de vorige, goedgekeurde versie: ruimer (nieuwe
              toegang, de gevaarlijke kant) en strenger. Een mens leest dan alleen de wijzigingen na (2026-12-06).
  rebuild     de regels van een oudere run terug uit het echte beleid en de verschillen die bench.rules opsloeg
              (vóór keten13 sloeg die de regels zelf niet op).

Een regelset heeft de vorm die check() kent: {"servers": {ip: {"clients": {ip: {"write": bool}}, "functions": [...],
"map": {table: [first, last]}}}}. Alleen de standaardbibliotheek."""
import ast
import collections
import re

from . import grfics


def _items(rules):
    """Een regelset als losse onderdelen, elk met zijn waarde."""
    out = {}
    for ip, s in rules["servers"].items():
        out[("server", ip)] = True
        for c, v in s["clients"].items():
            out[("client", ip, c)] = bool(v["write"])
        for fc in s["functions"]:
            out[("function", ip, int(fc))] = True
        for table, span in s["map"].items():
            out[("map", ip, table)] = (int(span[0]), int(span[1]))
    return out


def vote(rule_sets):
    """De regelset van de meerderheid, en de onderdelen waarover niet iedereen het eens is: een lijst van (sleutel,
    zin), met als sleutel ("server", ip), ("client", ip, client), ("function", ip, fc) of ("map", ip, tabel)."""
    n = len(rule_sets)
    present, values = collections.Counter(), collections.defaultdict(collections.Counter)
    for rules in rule_sets:
        for key, value in _items(rules).items():
            present[key] += 1
            values[key][value] += 1
    servers, disputed = {}, []
    for key in sorted(present, key=lambda k: (k[1], k[0] != "server", str(k))):
        count = present[key]
        value, votes = values[key].most_common(1)[0]
        if count < n or votes < count:
            shown = {v if not isinstance(v, bool) else ("write" if v else "read only"): c for v, c in values[key].items()}
            disputed.append((key, f"{' '.join(str(k) for k in key)}: in {count} of {n}" + (f", {shown}" if len(shown) > 1 else "")))
        if count * 2 <= n:
            continue
        kind, ip = key[0], key[1]
        if kind != "server" and present[("server", ip)] * 2 <= n:
            continue
        server = servers.setdefault(ip, {"clients": {}, "functions": [], "map": {}})
        if kind == "client":
            server["clients"][key[2]] = {"write": value}
        elif kind == "function":
            server["functions"].append(key[2])
        elif kind == "map":
            server["map"][key[2]] = list(value)
    for s in servers.values():
        s["functions"].sort()
    return {"servers": servers}, disputed


def unexercised(rules, transactions):
    """Wat deze regels toestaan zonder dat het in dit (normale) verkeer voorkomt: een lijst van (sleutel, zin). De
    sleutel heeft dezelfde vorm als bij too_permissive: (server, "server"), (server, "client <ip>"), (server, "write
    <ip>"), (server, "function <fc>") of (server, "map <tabel>")."""
    servers, clients, writes, functions, spans = set(), set(), set(), set(), {}
    for t in transactions:
        servers.add(t["dst"])
        clients.add((t["dst"], t["src"]))
        functions.add((t["dst"], t["fc"]))
        if t["fc"] in grfics.WRITE_CODES:
            writes.add((t["dst"], t["src"]))
        table = grfics.TABLES.get(t["fc"])
        if table and t["addr"] is not None and t["count"]:
            lo, hi = spans.get((t["dst"], table), (t["addr"], t["addr"] + t["count"] - 1))
            spans[(t["dst"], table)] = (min(lo, t["addr"]), max(hi, t["addr"] + t["count"] - 1))
    flags = []
    for ip, s in sorted(rules["servers"].items()):
        if ip not in servers:
            flags.append(((ip, "server"), f"server {ip}: no traffic at all"))
            continue
        for c, v in sorted(s["clients"].items()):
            if (ip, c) not in clients:
                flags.append(((ip, f"client {c}"), f"server {ip}, client {c}: never contacts it"))
            elif v["write"] and (ip, c) not in writes:
                flags.append(((ip, f"write {c}"), f"server {ip}, client {c}: may write, never writes"))
        for fc in s["functions"]:
            if (ip, int(fc)) not in functions:
                flags.append(((ip, f"function {fc}"), f"server {ip}, function code {fc}: never used"))
        for table, (lo, hi) in sorted(s["map"].items()):
            span = spans.get((ip, table))
            if span is None:
                flags.append(((ip, f"map {table}"), f"server {ip}, {table} {lo}-{hi}: never touched"))
            elif lo < span[0] or hi > span[1]:
                flags.append(((ip, f"map {table}"), f"server {ip}, {table} {lo}-{hi}: traffic only touches {span[0]}-{span[1]}"))
    return flags


def too_permissive(real, written):
    """De onderdelen waarin de geschreven regels meer toestaan dan het echte beleid, als sleutels (zie unexercised)."""
    out = set()
    for ip, w in written["servers"].items():
        r = real["servers"].get(ip)
        if r is None:
            out.add((ip, "server"))
            continue
        for c, v in w["clients"].items():
            if c not in r["clients"]:
                out.add((ip, f"client {c}"))
            elif v["write"] and not r["clients"][c]["write"]:
                out.add((ip, f"write {c}"))
        for fc in set(w["functions"]) - set(r["functions"]):
            out.add((ip, f"function {fc}"))
        for table, (lo, hi) in w["map"].items():
            span = r["map"].get(table)
            if span is None or lo < span[0] or hi > span[1]:
                out.add((ip, f"map {table}"))
    return out


def covered(flags, problem):
    """Wijst de lijst van unexercised dit te ruime onderdeel aan? Een vlag op de hele server telt ook."""
    keys = {key for key, _ in flags}
    return problem in keys or (problem[0], "server") in keys


def _describe(key, old, new):
    ip, what = key
    if what == "server":
        return f"server {ip}: " + ("new" if ip in new["servers"] else "gone")
    kind, _, arg = what.partition(" ")
    a, b = old["servers"].get(ip, {}), new["servers"].get(ip, {})
    if kind == "client":
        if arg in b.get("clients", {}):
            return f"{arg} may now contact {ip}" + (" and write" if b["clients"][arg]["write"] else ", read only")
        return f"{arg} may no longer contact {ip}"
    if kind == "write":
        return f"{arg} may now write to {ip}" if b["clients"][arg]["write"] else f"{arg} may no longer write to {ip}"
    if kind == "function":
        return f"function code {arg} on {ip}: " + ("now allowed" if int(arg) in b.get("functions", []) else "no longer allowed")
    span = lambda s: "-".join(map(str, s["map"][arg])) if arg in s.get("map", {}) else "none"  # noqa: E731
    return f"{ip} {arg}: {span(a)} becomes {span(b)}"


def changes(old, new):
    """Wat new anders doet dan old, de vorige goedgekeurde versie: {"wider": [(sleutel, zin)], "narrower": [...]}.
    Wider is nieuwe toegang (dezelfde sleutels als too_permissive); narrower is toegang die wegvalt."""
    out = {}
    for name, keys, a, b in (("wider", too_permissive(old, new), old, new), ("narrower", too_permissive(new, old), old, new)):
        out[name] = sorted((key, _describe(key, a, b)) for key in keys)
    return out


def widened(old, new, normal=None):
    """De registerbereiken die new alleen groter maakt dan old: het nieuwe bereik omvat het oude en is groter. Een
    bereik dat opschuift (0-0 wordt 1-1) telt niet. Met normal (het normale verkeer van de controle) alleen de
    bereiken die daarna verder gaan dan dat verkeer: groter maken tot wat het verkeer gebruikt, rechtvaardigen de
    labels; verder niet. Lijst van (server, tabel, oud, nieuw)."""
    beyond = None if normal is None else {key for key, _ in unexercised(new, normal)}
    out = []
    for ip, s in new["servers"].items():
        before = old["servers"].get(ip, {}).get("map", {})
        for table, (lo, hi) in s["map"].items():
            if table in before:
                a, b = before[table]
                if lo <= a and hi >= b and (lo, hi) != (a, b) and (beyond is None or (ip, f"map {table}") in beyond):
                    out.append((ip, table, [a, b], [lo, hi]))
    return sorted(out)


_DIFF = re.compile(r"^(\S+) (clients|function codes|map): (.*) instead of (.*)$")


def rebuild(real, diffs):
    """De regels van een run uit het echte beleid en zijn verschillen (bench.rules.differences). Van een extra
    server weten we alleen dat hij er was: die krijgt lege regels."""
    rules = {"servers": {ip: {"clients": {c: {"write": v["write"]} for c, v in s["clients"].items()},
                              "functions": list(s["functions"]), "map": {k: list(v) for k, v in s["map"].items()}}
                         for ip, s in real["servers"].items()}}
    for diff in diffs:
        if diff.endswith(": extra"):
            rules["servers"][diff[:-7]] = {"clients": {}, "functions": [], "map": {}}
            continue
        if diff.endswith(": missing"):
            rules["servers"].pop(diff[:-9], None)
            continue
        m = _DIFF.match(diff)
        if not m:
            raise ValueError(f"onbekend verschil {diff!r}")
        ip, kind, value = m.group(1), m.group(2), ast.literal_eval(m.group(3))
        if kind == "clients":
            rules["servers"][ip]["clients"] = {c: {"write": w} for c, w in value.items()}
        elif kind == "function codes":
            rules["servers"][ip]["functions"] = value
        else:
            rules["servers"][ip]["map"] = value
    return rules


def wrong_items(real, written):
    """De sleutels (zie vote) waarin deze regels van het echte beleid verschillen."""
    a, b = _items(real), _items(written)
    return {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
