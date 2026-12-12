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
from deployment import MODEL_NAME, REPO, ask, check_tools, output, ssh_options, stop, yes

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
            stop("Er is nog niets uitgerold (Terraform kent geen public_ip).\n   💡 Eerst: python scripts/deployment.py omgeving")
        target, options = f"ubuntu@{ip}", ssh_options()
    # Zijn er al goedgekeurde regels, dan mag je ook meteen door naar wat je ermee doet.
    if not (APPROVED.is_file() and deployment.INTERACTIVE
            and not yes("✍️  Er zijn al goedgekeurde regels. Nieuwe regels laten schrijven?", "y")):
        write_rules(ip, target, options)
    if APPROVED.is_file():
        use_rules(ip)


def write_rules(ip, target, options):
    found = sorted((REPO / "data").glob("grfics-*.json"))
    if not found:
        # Zonder opname kan de poort niet controleren: eerst een eigen opname maken (deployment.py data).
        print("\n📼 Er is nog geen opname om de regels mee te controleren; die maak ik nu eerst.")
        import run_data
        run_data.run()
        found = sorted((REPO / "data").glob("grfics-*.json"))
        if not found:
            stop("Er staat nog steeds geen opname in data/.")
    # De opname van 17-11 is de controle uit het onderzoek; anders de oudste die er is.
    guard = "grfics-2026-11-17.json" if (REPO / "data" / "grfics-2026-11-17.json").exists() else found[0].name
    texts = sorted(p.relative_to(REPO).as_posix() for pattern in ("*.md", "beleid*/*.md") for p in (REPO / "data").glob(pattern)
                   if p.name != "NALEZEN.md")
    # Je eigen beleid (een kopie van data/beleid.voorbeeld.md) als het er is; anders de nette tekst.
    text = "data/beleid.md" if (REPO / "data" / "beleid.md").is_file() else "net"
    models = output("ollama_models")
    # De laatst goedgekeurde regels zijn de vorige versie; de eerste keer is er geen.
    previous = APPROVED.relative_to(REPO).as_posix() if APPROVED.is_file() else "geen"
    name = f"{datetime.date.today().isoformat()}-regels"
    if deployment.INTERACTIVE:
        print("\n📄 De beleidsteksten: net (gemaakt uit het beleid van de opname), " + ", ".join(texts)
              + ", of een eigen .md- of .txt-bestand in de repo")
        text = ask("📄 Welke beleidstekst", text, TEXT)
        print("\n🛡️  De opnames: " + ", ".join(f.name for f in found))
        guard = ask("🛡️  Welke oude, gelabelde opname als controle", guard, r"grfics-[A-Za-z0-9._-]{1,60}\.json")
        models = ask("🧠 Welke modellen (elk schrijft één regelset)", models, rf"{MODEL_NAME}(,{MODEL_NAME})*")
        previous = ask("📚 De vorige goedgekeurde regels (een .json-bestand in de repo), of geen bij de eerste versie",
                       previous, RULES)
        name = ask("🏷️  Naam van deze run", name, r"[A-Za-z0-9._-]{1,60}")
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

    # Naar de VM: de controle en de beleidstekst, onder een vaste naam. Lijsten van argumenten, geen shell.
    ssh, scp = shutil.which("ssh"), shutil.which("scp")
    subprocess.run([ssh, *options, target, "mkdir -p /opt/cydes/data /opt/cydes/invoer"], cwd=REPO, check=False)
    if subprocess.run([scp, *options, str(local_guard), f"{target}:/opt/cydes/data/{guard}"], cwd=REPO).returncode != 0:
        stop("De opname naar de VM kopiëren werkte niet; de melding staat hierboven.")
    source = ""
    if policy_file is not None:
        if subprocess.run([scp, *options, str(policy_file), f"{target}:/opt/cydes/invoer/{name}.md"], cwd=REPO).returncode != 0:
            stop("De beleidstekst naar de VM kopiëren werkte niet; de melding staat hierboven.")
        source = f"--policy-file invoer/{name}.md"
    remote = f"results/{name}.jsonl"
    count = len(models.split(","))
    print(f"\n🏁 {count} regelset{'s' if count > 1 else ''} op {ip}, met hooguit 3 keer herstellen. Zonder GPU duurt dat een paar "
          "minuten per model; laat dit venster open.\n", flush=True)
    # Elk argument is hierboven beperkt tot veilige tekens. Dezelfde naam begint opnieuw: het oude bestand gaat weg.
    command = (f"cd /opt/cydes && rm -f {remote} && venv/bin/python -m bench.rules --models {models} --dataset data/{guard} "
               f"--temperatures 0 --repair 3 --no-widen {source} --out {remote}")
    finished = subprocess.run([ssh, *options, target, command], cwd=REPO).returncode == 0

    local = REPO / "results" / f"{name}.jsonl"
    local.parent.mkdir(exist_ok=True)
    if subprocess.run([scp, *options, f"{target}:/opt/cydes/{remote}", str(local)], cwd=REPO).returncode != 0:
        stop("De regels ophalen werkte niet; ze staan nog op de VM in /opt/cydes/results/.")
    checked = datasets.load(local_guard)
    done = None
    for line in local.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        model = row["model"]
        print(f"\n🧠 {model}")
        if not row.get("readable"):
            print("❌ Het antwoord van het model was niet te lezen. Probeer het opnieuw, of met een ander model.")
            continue
        out = REPO / "results" / f"{name}-{model.replace(':', '-').replace('/', '-')}.json"
        out.write_text(json.dumps({"servers": row["rules"]["servers"]}, indent=1) + "\n", encoding="utf-8")
        print(f"📝 De regels: {out.relative_to(REPO)}")
        result = poort.gate(row["rules"], checked, previous_rules)
        if not result["approved"]:
            print("\n" + poort.readable(row["rules"], result["marks"]) + "\n")
        print(poort.describe(result))
        source = out.relative_to(REPO).as_posix()
        if done:
            print(f"   (de regels van {done} zijn al goedgekeurd)")
        elif result["approved"]:
            approve(row["rules"], "poort", model, text, source)
            done = model
        elif not result["control"]["passed"]:
            print("   Deze regels beoordelen de opname niet goed; goedkeuren kan niet. Maak het beleid duidelijker en probeer opnieuw.")
        elif not deployment.INTERACTIVE:
            print("   Zonder terminal keurt niemand goed; draai het opnieuw in een terminal, of lees na met python -m bench.poort.")
        elif yes(f"✍️  Je hebt de regels hierboven nagelezen. Keur je de regels van {model} goed?"):
            approve(row["rules"], "mens", model, text, source)
            done = model
    if not finished:
        stop("Niet alle modellen zijn klaar; hierboven staat wat er al is.\n"
             "   💡 Opnieuw: python scripts/deployment.py bench regels", icon="⏸️")
    if done:
        print(f"\n🎉 Goedgekeurd: de regels van {done} staan in {APPROVED.relative_to(REPO).as_posix()}. De volgende keer zijn ze de\n"
              "   vorige versie, en leest een mens alleen wat er verandert.\n")
    else:
        print("\n🟡 Niets goedgekeurd. Maak het beleid duidelijker en draai het opnieuw. Los nalezen kan ook:\n"
              f"   python -m bench.poort <regels.json> --guard data/{guard} --previous <vorige.json>\n")


def use_rules(ip):
    """Stap 4: wat je met de goedgekeurde regels doet."""
    rules = poort.load_rules(APPROVED)
    if not deployment.INTERACTIVE:
        print("💡 Met de goedgekeurde regels: python -m bench.live, python -m bench.controleer data/raw/<opname>, of python -m bench.router "
              + APPROVED.relative_to(REPO).as_posix())
        return
    print("\n🛡️  Wat doe je met de goedgekeurde regels?\n"
          "   live     meekijken met al het verkeer van de PLC, en alarm slaan bij een overtreding (Ctrl+C stopt)\n"
          "   opname   een opname controleren: wie breekt welke regel, en is elke aanval gevangen\n"
          "   router   in de IDS van de router zetten (Suricata: alleen alarm), en wie wil blokkeert ook met iptables\n"
          "   uit      de regels weer van de router halen\n"
          "   klaar    niets meer")
    choice = "live"
    while True:
        choice = ask("🛡️  Kies live, opname, router, uit of klaar", choice, r"live|opname|router|uit|klaar")
        if choice == "klaar":
            return
        {"live": watch_live, "opname": check_recording, "router": to_router, "uit": off_router}[choice](rules, ip)
        choice = "klaar"


# Op de GRFICS-VM, in de netwerknaamruimte van de PLC (zoals bench/collect.py opneemt): al het Modbus-verkeer van de
# PLC, ook binnen het ICS-netwerk. -U: elk pakket meteen; -w -: als pcap naar ssh. Vaste tekst, geen invoer erin.
CAPTURE = ("sudo nsenter -t $(sudo docker inspect -f '{{.State.Pid}}' plc) -n "
           "tcpdump -i eth1 -nn -U -w - 'tcp port 502' 2>/dev/null")


def watch_live(rules, ip, seconds=None):
    if output("grfics") != "true":
        print("❌ GRFICSv3 staat niet aan in deze omgeving.")
        return None
    options = ["-p", "2222", *ssh_options()]
    proc = subprocess.Popen([shutil.which("ssh"), *options, f"ubuntu@{ip}", CAPTURE], stdout=subprocess.PIPE, cwd=REPO)
    try:
        result = live.watch(rules, proc.stdout, lambda line: print(line, flush=True), seconds)
    finally:
        proc.terminate()
    print(f"✋ Gestopt: {result['requests']} verzoeken gecontroleerd, {sum(result['violations'].values())} overtredingen.")
    return result


def check_recording(rules, ip):
    raws = sorted(p.name for p in (REPO / "data" / "raw").glob("*") if (p / "capture.pcap").is_file())
    print("\n📼 Een nieuwe opname maakt het script in GRFICS: normaal verkeer en een paar aanvallen."
          + (f" Bestaande opnames: {', '.join(raws)}." if raws else ""))
    which = ask("📼 Welke opname: nieuw, of de naam van een bestaande", "nieuw", r"nieuw|[A-Za-z0-9._-]{1,60}")
    if which == "nieuw":
        import run_data
        folder = run_data.run()
    else:
        folder = REPO / "data" / "raw" / which
    if not (folder / "capture.pcap").is_file():
        print(f"❌ {folder.relative_to(REPO)} heeft geen capture.pcap.")
        return
    transactions, marks = controleer.load(folder)
    print("\n" + controleer.describe(rules, controleer.check(rules, transactions, marks)))


def _router(ip, command, script=None):
    """Een opdracht in de router-container op de GRFICS-VM; script gaat via stdin naar sh in de router."""
    options = ["-p", "2222", *ssh_options()]
    # Als bytes, niet als tekst: op Windows wordt \n anders \r\n, en dan stopt sh in de router al bij de eerste regel.
    data = script.encode("utf-8") if script is not None else None
    return subprocess.run([shutil.which("ssh"), *options, f"ubuntu@{ip}", command], cwd=REPO, input=data).returncode == 0


def to_router(rules, ip):
    if output("grfics") != "true":
        print("❌ GRFICSv3 staat niet aan in deze omgeving.")
        return
    text = router.suricata_rules(rules)
    local = REPO / "results" / "cydes.rules"
    local.parent.mkdir(exist_ok=True)
    local.write_text(text, encoding="utf-8")
    count = sum(line.startswith("alert") for line in text.splitlines())
    print(f"\n📜 {count} Suricata-regels ({local.relative_to(REPO)}). Ze slaan alarm en blokkeren niets. Suricata zit in de\n"
          "   router en ziet alleen verkeer tussen de DMZ en het ICS-netwerk (zoals de HMI en de Kali naar de PLC).")
    copy = ["-P", "2222", *ssh_options()]
    if subprocess.run([shutil.which("scp"), *copy, str(local), f"ubuntu@{ip}:/tmp/cydes.rules"], cwd=REPO).returncode != 0 or not _router(
            ip, "sudo docker cp /tmp/cydes.rules router:/etc/suricata/rules/cydes.rules && sudo docker exec router suricatasc -c reload-rules"):
        print("❌ De regels in de router zetten werkte niet; de melding staat hierboven.")
        return
    print(f"✅ Suricata gebruikt de regels nu. De alarmen: ssh -p 2222 ubuntu@{ip} 'sudo docker exec router tail -f /var/log/suricata/fast.log',\n"
          "   of het IDS-scherm van de router.")
    script = router.iptables_script(rules)
    print("\n🧱 Blokkeren met iptables: op poort 502 laat de router dan alleen door wie in de regels staat. Een fout in de regels\n"
          "   legt dan verkeer stil, en het webscherm van de router kan het overschrijven. Dit zou het worden:\n"
          + "\n".join(f"   {line}" for line in script.splitlines()))
    if yes("Ook blokkeren?", "n"):
        print("✅ Blokkeert nu." if _router(ip, "sudo docker exec -i router sh", script) else "❌ Blokkeren werkte niet.")


def off_router(rules, ip):
    removed = _router(ip, "sudo docker exec router rm -f /etc/suricata/rules/cydes.rules && sudo docker exec router suricatasc -c reload-rules")
    unblocked = _router(ip, "sudo docker exec -i router sh", router.IPTABLES_UNDO)
    print("✅ De regels zijn van de router." if removed and unblocked else "❌ Niet alles ging goed; de melding staat hierboven.")
