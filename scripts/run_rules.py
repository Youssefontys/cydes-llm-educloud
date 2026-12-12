# De werkende aanpak op de VM: de AI zet een beleidstekst om in regels, en de poort (bench/poort.py) beslist of ze
# automatisch goedgekeurd worden of naar een mens gaan. Start via deployment.py bench, keuze regels.
# Op de VM draait bench.rules met temperatuur 0, --repair 3 en --no-widen, zoals in de concluderende meting
# (2026-12-07). De poort draait daarna hier, op de opgehaalde regels; hij heeft geen model nodig.
# Goedgekeurd (door de poort, of door een mens die de leesbare lijst naleest en ja zegt) komen de regels in
# data/regels.goedgekeurd.json, met wie, wanneer en waaruit; een kopie gaat naar data/goedgekeurd/. De volgende run
# neemt dat bestand als vorige versie, zodat een mens daarna alleen de wijzigingen naleest.

import datetime
import getpass
import json
import shutil
import subprocess
import sys

import deployment
from deployment import MODEL_NAME, REPO, ask, output, stop, yes

sys.path.insert(0, str(REPO))
from bench import datasets, poort  # noqa: E402  (alleen de standaardbibliotheek)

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


def run(ip, target, options):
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
