# De werkende aanpak: de AI zet een beleidstekst om in regels, en de poort (bench/poort.py) beslist of ze automatisch
# goedgekeurd worden of naar een mens gaan. Start via deployment.py beleid (of het oude bench, keuze regels).
# Op de VM draait bench.rules met temperatuur 0, --repair 3 en --no-widen, zoals in de concluderende meting
# (2026-12-07). De poort draait daarna hier, op de opgehaalde regels; hij heeft geen model nodig.
# Goedgekeurd (door de poort, of door een mens die de leesbare lijst naleest en ja zegt) komen de regels in
# data/regels.goedgekeurd.json, met wie, wanneer en waaruit; een kopie gaat naar data/goedgekeurd/. De volgende run
# neemt dat bestand als vorige versie, zodat een mens daarna alleen de wijzigingen naleest.
# Daarna, met de goedgekeurde regels: live meekijken met het verkeer van de PLC (bench/live.py, de standaard), een
# opname controleren (bench/controleer.py), of de regels in de router van GRFICSv3 zetten: Suricata slaat alarm, en wie
# wil blokkeert ook met iptables (bench/router.py).

import datetime
import getpass
import json
import shutil
import subprocess
import sys

import deployment
from deployment import (INDENT, MODEL_NAME, REPO, Spinner, ask, block, check_tools, heading, info, ok, output, remote,
                        ssh_options, stop, warn, yes)

sys.path.insert(0, str(REPO))
from bench import controleer, datasets, live, poort, router  # noqa: E402  (alleen de standaardbibliotheek)

# Een pad vanaf de root van de repo; geen spaties of tekens die iets anders kunnen betekenen.
TEXT = r"net|[A-Za-z0-9._/-]{1,120}\.(md|txt)"
RULES = r"geen|[A-Za-z0-9._/-]{1,120}\.json"
APPROVED = REPO / "data" / "regels.goedgekeurd.json"
ARCHIVE = REPO / "data" / "goedgekeurd"


def approve(rules, by, model, text, source):
    """Leg een goedgekeurde regelset vast: de huidige versie, en een kopie met de tijd erin."""
    now = datetime.datetime.now().isoformat(timespec="seconds")
    record = {"servers": rules["servers"],
              "goedgekeurd": {"door": by, "wie": getpass.getuser() if by == "mens" else "de poort", "op": now,
                              "model": model, "beleid": text, "regels": source}}
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    body = json.dumps(record, indent=1, ensure_ascii=False) + "\n"
    (ARCHIVE / f"{now.replace(':', '-')}.json").write_text(body, encoding="utf-8")
    APPROVED.write_text(body, encoding="utf-8")


def run(ip=None, target=None, options=None):
    if ip is None:
        check_tools("bench")
        ip = output("public_ip")
        if not ip:
            stop("Er is nog niets neergezet (Terraform kent geen public_ip).\nEerst: python scripts/deployment.py omgeving")
        target, options = f"ubuntu@{ip}", ssh_options()
    # Zijn er al goedgekeurde regels, dan mag je ook meteen door naar wat je ermee doet.
    if APPROVED.is_file() and deployment.INTERACTIVE:
        heading(f"📚 Er zijn al goedgekeurde regels ({APPROVED.relative_to(REPO).as_posix()})")
    if not (APPROVED.is_file() and deployment.INTERACTIVE and not yes("Nieuwe regels laten schrijven?", "y")):
        write_rules(ip, target, options)
    if APPROVED.is_file():
        use_rules(ip)


def write_rules(ip, target, options):
    found = sorted((REPO / "data").glob("grfics-*.json"))
    if not found:
        # Zonder opname kan de poort niet controleren; run_data legt zelf uit wat er gebeurt.
        import run_data
        run_data.run(simple=True)
        found = sorted((REPO / "data").glob("grfics-*.json"))
        if not found:
            stop("Er staat nog steeds geen opname in data/.")
    import profiel
    simple = profiel.current() == "beleid"
    # Bij het onderzoek de controle van 17-11; bij je eigen beleid je nieuwste eigen opname.
    research = "grfics-2026-11-17.json"
    guard = research if not simple and (REPO / "data" / research).exists() else max(found, key=lambda f: f.stat().st_mtime).name
    texts = sorted(p.relative_to(REPO).as_posix() for pattern in ("*.md", "beleid*/*.md") for p in (REPO / "data").glob(pattern)
                   if p.name != "NALEZEN.md")
    # Je eigen beleid (een kopie van data/beleid.voorbeeld.md) als het er is; anders de nette tekst.
    text = "data/beleid.md" if (REPO / "data" / "beleid.md").is_file() else "net"
    models = output("ollama_models")
    # De laatst goedgekeurde regels zijn de vorige versie; de eerste keer is er geen.
    previous = APPROVED.relative_to(REPO).as_posix() if APPROVED.is_file() else "geen"
    name = f"{datetime.date.today().isoformat()}-regels"
    if simple:
        # Je eigen beleid: het script kiest alles zelf en laat zien wat het gebruikt.
        heading("📋 Wat de AI gebruikt")
        ok(f"Beleid: {text}" + ("" if text != "net" else " (er is nog geen data/beleid.md: de tekst uit je opname)"))
        ok(f"Controle: {guard} (je nieuwste opname)")
        ok(f"Vorige versie: {previous}" + (" (de eerste keer leest een mens de hele lijst na)" if previous == "geen" else ""))
        ok(f"Modellen: {models}")
    elif deployment.INTERACTIVE:
        heading("📄 Welk beleid?")
        info("net (gemaakt uit het beleid van de opname), " + ", ".join(texts) + ",\nof een eigen .md- of .txt-bestand in de repo")
        text = ask("Welke beleidstekst", text, TEXT, said="Beleid")
        heading("🛡️  Waarmee controleert de poort?")
        info("De opnames: " + ", ".join(f.name for f in found))
        guard = ask("Welke oude, gelabelde opname als controle", guard, r"grfics-[A-Za-z0-9._-]{1,60}\.json", said="Controle")
        previous = ask("De vorige goedgekeurde regels (een .json-bestand in de repo), of geen bij de eerste versie", previous, RULES,
                       said="Vorige versie")
        heading("🧠 Wie schrijft de regels?")
        models = ask("Welke modellen (elk schrijft één regelset)", models, rf"{MODEL_NAME}(,{MODEL_NAME})*", said="Modellen")
        name = ask("Naam van deze run", name, r"[A-Za-z0-9._-]{1,60}", said="Naam")
    local_guard = REPO / "data" / guard
    if not local_guard.exists():
        stop(f"{local_guard.relative_to(REPO)} bestaat niet.")
    policy_file = None if text == "net" else REPO / text
    if policy_file is not None and not policy_file.is_file():
        stop(f"{text} bestaat niet.")
    previous_rules = None
    if previous != "geen":
        try:
            previous_rules = poort.load_rules(REPO / previous)
        except (OSError, ValueError) as error:
            stop(f"De vorige regels zijn niet te lezen: {error}")

    count = len(models.split(","))
    heading(f"✍️  De AI schrijft {count} regelset{'s' if count > 1 else ''} op {ip}")
    # Naar de VM: de controle en de beleidstekst, onder een vaste naam. Lijsten van argumenten, geen shell.
    ssh, scp = shutil.which("ssh"), shutil.which("scp")
    with Spinner("De opname en het beleid naar de VM") as spinner:
        remote(ip, "mkdir -p /opt/cydes/data /opt/cydes/invoer")
        copied = subprocess.run([scp, *options, str(local_guard), f"{target}:/opt/cydes/data/{guard}"], cwd=REPO,
                                capture_output=True).returncode == 0
        if copied and policy_file is not None:
            copied = subprocess.run([scp, *options, str(policy_file), f"{target}:/opt/cydes/invoer/{name}.md"], cwd=REPO,
                                    capture_output=True).returncode == 0
        spinner.done = "Op de VM" if copied else None
    if not copied:
        stop("De opname of het beleid naar de VM kopiëren werkte niet.\nZit je op de VPN van Fontys?")
    source = f"--policy-file invoer/{name}.md" if policy_file is not None else ""
    remote_out = f"results/{name}.jsonl"
    # Elk argument is hierboven beperkt tot veilige tekens. Dezelfde naam begint opnieuw: het oude bestand gaat weg.
    command = (f"cd /opt/cydes && rm -f {remote_out} && venv/bin/python -m bench.rules --models {models} --dataset data/{guard} "
               f"--temperatures 0 --repair 3 --no-widen {source} --out {remote_out}")
    with Spinner(f"Schrijven, met hooguit 3 keer herstellen; zonder GPU een paar minuten per model (0 van {count})") as spinner:
        process = subprocess.Popen([ssh, *options, target, command], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   text=True, encoding="utf-8", errors="replace")
        written = 0
        for _ in process.stdout:
            written += 1
            spinner.text = f"Schrijven, met hooguit 3 keer herstellen; zonder GPU een paar minuten per model ({written} van {count})"
        finished = process.wait() == 0
        spinner.done = f"{written} van {count} geschreven" if finished else None
    local = REPO / "results" / f"{name}.jsonl"
    local.parent.mkdir(exist_ok=True)
    if subprocess.run([scp, *options, f"{target}:/opt/cydes/{remote_out}", str(local)], cwd=REPO, capture_output=True).returncode != 0:
        stop("De regels ophalen werkte niet; ze staan nog op de VM in /opt/cydes/results/.")
    checked = datasets.load(local_guard)
    done, passed_control = None, False
    for line in local.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        model = row["model"]
        heading(f"🧠 {model}")
        if not row.get("readable"):
            warn("Het antwoord van het model was niet te lezen. Probeer het opnieuw, of met een ander model.")
            continue
        out = REPO / "results" / f"{name}-{model.replace(':', '-').replace('/', '-')}.json"
        out.write_text(json.dumps({"servers": row["rules"]["servers"]}, indent=1) + "\n", encoding="utf-8")
        ok(f"De regels: {out.relative_to(REPO)} (in {row.get('seconds', 0) / 60:.1f} minuut)")
        result = poort.gate(row["rules"], checked, previous_rules)
        passed_control = passed_control or result["control"]["passed"]
        if not result["approved"]:
            print()
            block(poort.readable(row["rules"], result["marks"]))
            print()
        block(poort.describe(result))
        source = out.relative_to(REPO).as_posix()
        if done:
            info(f"De regels van {done} zijn al goedgekeurd")
        elif result["approved"]:
            approve(row["rules"], "poort", model, text, source)
            done = model
        elif not result["control"]["passed"]:
            warn("Deze regels beoordelen de opname niet goed; goedkeuren kan niet. Maak het beleid duidelijker en probeer opnieuw.")
        elif not deployment.INTERACTIVE:
            info("Zonder terminal keurt niemand goed; draai het opnieuw in een terminal, of lees na met python -m bench.poort.")
        elif yes(f"Je hebt de regels hierboven nagelezen. Keur je de regels van {model} goed?"):
            approve(row["rules"], "mens", model, text, source)
            done = model
    if not finished:
        stop("Niet alle modellen zijn klaar; hierboven staat wat er al is.\nOpnieuw: python scripts/deployment.py beleid")
    if done:
        heading(f"🎉 Goedgekeurd: de regels van {done}")
        info(f"Ze staan in {APPROVED.relative_to(REPO).as_posix()}. De volgende keer zijn ze de vorige versie, en lees je\n"
             "alleen wat er verandert.")
    else:
        heading("⚠️  Niets goedgekeurd")
        if not passed_control:
            info("Geen regelset haalde de controle. Maak het beleid duidelijker en draai het opnieuw.")
        else:
            info("Lees de regels hierboven na en keur ze goed: draai dit opnieuw in een terminal. Los nalezen kan ook:\n"
                 f"python -m bench.poort <regels.json> --guard data/{guard} --previous <vorige.json>")


def use_rules(ip):
    """Stap 4: wat je met de goedgekeurde regels doet."""
    rules = poort.load_rules(APPROVED)
    heading("🛡️  Wat doe je met de goedgekeurde regels?")
    if not deployment.INTERACTIVE:
        info("python -m bench.live, python -m bench.controleer data/raw/<opname>, of python -m bench.router "
             + APPROVED.relative_to(REPO).as_posix())
        return
    info("live     meekijken met al het verkeer van de PLC, en alarm slaan bij een overtreding (Ctrl+C stopt)\n"
         "opname   een opname controleren: wie breekt welke regel, en is elke aanval gevangen\n"
         "router   in de IDS van de router zetten (Suricata: alleen alarm), en wie wil blokkeert ook met iptables\n"
         "uit      de regels weer van de router halen\n"
         "klaar    niets meer")
    choice = "live"
    while True:
        choice = ask("Kies live, opname, router, uit of klaar", choice, r"live|opname|router|uit|klaar", said="Gekozen")
        if choice == "klaar":
            return
        {"live": watch_live, "opname": check_recording, "router": to_router, "uit": off_router}[choice](rules, ip)
        heading("🛡️  Nog iets met de goedgekeurde regels?")
        choice = "klaar"


# Op de GRFICS-VM, in de netwerknaamruimte van de PLC (zoals bench/collect.py opneemt): al het Modbus-verkeer van de
# PLC, ook binnen het ICS-netwerk. -U: elk pakket meteen; -w -: als pcap naar ssh. Vaste tekst, geen invoer erin.
CAPTURE = ("sudo nsenter -t $(sudo docker inspect -f '{{.State.Pid}}' plc) -n "
           "tcpdump -i eth1 -nn -U -w - 'tcp port 502' 2>/dev/null")


def watch_live(rules, ip, seconds=None):
    heading("👀 Live meekijken bij de PLC; Ctrl+C stopt")
    if output("grfics") != "true":
        warn("GRFICSv3 staat niet aan in deze omgeving.")
        return None
    options = ["-p", "2222", *ssh_options()]
    proc = subprocess.Popen([shutil.which("ssh"), *options, f"ubuntu@{ip}", CAPTURE], stdout=subprocess.PIPE, cwd=REPO)
    try:
        result = live.watch(rules, proc.stdout, lambda line: print(f"{INDENT}{line}", flush=True), seconds)
    finally:
        proc.terminate()
    broken = sum(result["violations"].values())
    (warn if broken else ok)(f"Gestopt: {result['requests']} verzoeken gecontroleerd, {broken} overtredingen")
    return result


def check_recording(rules, ip):
    heading("📼 Een opname controleren")
    raws = sorted(p.name for p in (REPO / "data" / "raw").glob("*") if (p / "capture.pcap").is_file())
    info("nieuw: het script neemt normaal verkeer en een paar aanvallen op in GRFICS"
         + (f"\nBestaande opnames: {', '.join(raws)}" if raws else ""))
    which = ask("Welke opname: nieuw, of de naam van een bestaande", "nieuw", r"nieuw|[A-Za-z0-9._-]{1,60}", said="Opname")
    if which == "nieuw":
        import run_data
        folder = run_data.run(simple=True)
        heading("📼 De opname controleren")
    else:
        folder = REPO / "data" / "raw" / which
    if not (folder / "capture.pcap").is_file():
        warn(f"{folder.relative_to(REPO)} heeft geen capture.pcap.")
        return
    with Spinner("Elk verzoek langs de regels") as spinner:
        transactions, marks = controleer.load(folder)
        result = controleer.check(rules, transactions, marks)
        spinner.done = None
    block(controleer.describe(rules, result))


def _router(ip, command, script=None):
    """Een opdracht in de router-container op de GRFICS-VM; script gaat via stdin naar sh in de router. Als bytes, niet
    als tekst: op Windows wordt \\n anders \\r\\n, en dan stopt sh in de router al bij de eerste regel."""
    return remote(ip, command, port=2222, data=script.encode("utf-8") if script is not None else None)[0]


def to_router(rules, ip):
    heading("📜 De regels in de IDS van de router (Suricata)")
    if output("grfics") != "true":
        warn("GRFICSv3 staat niet aan in deze omgeving.")
        return
    text = router.suricata_rules(rules)
    local = REPO / "results" / "cydes.rules"
    local.parent.mkdir(exist_ok=True)
    local.write_text(text, encoding="utf-8")
    count = sum(line.startswith("alert") for line in text.splitlines())
    info(f"{count} Suricata-regels ({local.relative_to(REPO)}). Ze slaan alarm en blokkeren niets. Suricata zit in de router\n"
         "en ziet alleen verkeer tussen de DMZ en het ICS-netwerk (zoals de HMI en de Kali naar de PLC).")
    copy = ["-P", "2222", *ssh_options()]
    with Spinner("In de router zetten en Suricata de regels laten herladen") as spinner:
        loaded = subprocess.run([shutil.which("scp"), *copy, str(local), f"ubuntu@{ip}:/tmp/cydes.rules"], cwd=REPO,
                                capture_output=True).returncode == 0 and _router(
            ip, "sudo docker cp /tmp/cydes.rules router:/etc/suricata/rules/cydes.rules && sudo docker exec router suricatasc -c reload-rules")
        spinner.done = "Suricata gebruikt de regels nu" if loaded else None
    if not loaded:
        warn("De regels in de router zetten werkte niet. Draait GRFICS? ssh -p 2222 ubuntu@<adres>, dan: sudo docker ps")
        return
    info(f"De alarmen: ssh -p 2222 ubuntu@{ip} 'sudo docker exec router tail -f /var/log/suricata/fast.log', of het\n"
         "IDS-scherm van de router.")
    script = router.iptables_script(rules)
    heading("🧱 Ook blokkeren met iptables?")
    info("Op poort 502 laat de router dan alleen door wie in de regels staat. Een fout in de regels legt dan verkeer\n"
         "stil, en het webscherm van de router kan het overschrijven. Dit zou het worden:\n" + script.rstrip())
    if yes("Ook blokkeren?"):
        if _router(ip, "sudo docker exec -i router sh", script):
            ok("Blokkeert nu; uit haalt het weer weg")
        else:
            warn("Blokkeren werkte niet.")


def off_router(rules, ip):
    heading("🧹 De regels van de router halen")
    with Spinner("Suricata-regels en iptables weg") as spinner:
        removed = _router(ip, "sudo docker exec router rm -f /etc/suricata/rules/cydes.rules && sudo docker exec router suricatasc -c reload-rules")
        unblocked = _router(ip, "sudo docker exec -i router sh", router.IPTABLES_UNDO)
        spinner.done = "De regels zijn van de router" if removed and unblocked else None
    if not (removed and unblocked):
        warn("Niet alles ging goed. Draait GRFICS? ssh -p 2222 ubuntu@<adres>, dan: sudo docker ps")
