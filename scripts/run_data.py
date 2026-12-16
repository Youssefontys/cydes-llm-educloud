# Een nieuwe dataset uit GRFICS: opnemen bij de PLC, de scenario's uitvoeren, ophalen en omzetten. Start via
# deployment.py opname (vroeger data). De opname draait op de GRFICS-VM (bench/collect.py), het omzetten hier (bench/build.py).
# De ruwe opname komt in data/raw/<naam>/ (niet in git), de dataset in data/grfics-<naam>.json (wel in git).
# Twee manieren van vragen:
# - kort (profiel beleid, of als beleid de opname zelf start): de opname is de controle voor de poort, dus het script
#   kiest wat daarvoor werkt: elke soort aanval een paar keer, met wisselende verzoeken, en vraagt alleen of er ook
#   aanvallen bij mogen die naar de PLC schrijven;
# - uitgebreid (profiel onderzoek): alle keuzes, zoals bij de opnames van het onderzoek.

import datetime
import shutil
import subprocess
import sys

import deployment
from deployment import REPO, Spinner, ask, check_tools, heading, info, ok, output, ssh_options, stop, yes


def run(simple=None):
    check_tools("data")
    ip = output("public_ip")
    if not ip:
        stop("Er is nog niets neergezet (Terraform kent geen public_ip).\nEerst: python scripts/deployment.py omgeving")
    if output("grfics") != "true":
        stop("GRFICSv3 staat niet aan in deze omgeving.\npython scripts/deployment.py omgeving, en kies bij GRFICSv3 ja.")
    if simple is None:
        import profiel
        simple = profiel.current() == "beleid"
    name, writes, repeats, baseline, varied = datetime.date.today().isoformat(), False, "3", "100", "vast"
    if simple:
        varied, writes = "1", True
        heading("📼 Een opname in GRFICS: eerst normaal verkeer, dan een paar aanvallen")
        info("Met deze opname controleert de poort straks je regels: beoordelen ze het normale verkeer als in orde, en elke\n"
             "aanval als overtreding? Er komen vier soorten aanvallen in, elk drie keer: een onbekend apparaat dat de PLC\n"
             "benadert, een verboden function code, registers buiten het toegestane gebied, en de HMI die schrijft.\n"
             "Dat laatste schrijft dezelfde waarde terug die er al stond: het proces verandert niet.")
        if deployment.INTERACTIVE:
            writes = yes("Ook de aanval waarbij de HMI naar de PLC schrijft?", "y")
        # Een naam die nog niet bestaat: de datum, en anders de datum met -2, -3, ...
        base, n = name, 2
        while (REPO / "data" / f"grfics-{name}.json").exists():
            name, n = f"{base}-{n}", n + 1
    elif deployment.INTERACTIVE:
        heading("🎲 Welke aanvallen?")
        info("vast   per soort steeds dezelfde aanval, zoals in de opnames van 17-11 en 27-11\n"
             "1/2/3  per herhaling een andere aanval, uit meerdere containers: de sets uit het onderzoek (bench/collect.py)")
        varied = ask("Welke aanvallen: vast, 1, 2 of 3", varied, r"vast|1|2|3", said="Aanvallen")
        heading("✍️  Ook de aanval die schrijft?")
        info("De andere aanvallen lezen alleen. Deze laat de HMI dezelfde waarde terugschrijven die er al stond: het proces\n"
             "verandert niet, maar het is wel een schrijfactie naar de PLC.")
        writes = yes("Ook de aanval die schrijft?")
        heading("⏱️  Hoe lang?")
        repeats = ask("Hoe vaak elke aanval", repeats, r"[1-9]\d?", said="Elke aanval")
        baseline = ask("Hoeveel seconden normaal verkeer vooraf (elke 8 seconden is één geldige case)", baseline,
                       r"[1-9]\d{1,3}", said="Seconden normaal verkeer")
        name = ask("Naam van deze opname", name, r"[A-Za-z0-9._-]{1,60}", said="Naam")
    folder, dataset = REPO / "data" / "raw" / name, REPO / "data" / f"grfics-{name}.json"
    if dataset.exists() and not (deployment.INTERACTIVE and yes(f"{dataset.relative_to(REPO)} bestaat al. Overschrijven?")):
        stop("Er is niets opgenomen; kies een andere naam.")
    target, options = f"ubuntu@{ip}", ["-p", "2222", *ssh_options()]
    copy = ["-P", "2222", *ssh_options()]
    remote = f"/tmp/cydes-collect/{name}"
    minutes = (int(baseline) + int(repeats) * (4 if writes else 3) * 12) / 60 + 1
    heading(f"🎬 Opnemen op de GRFICS-VM, ongeveer {minutes:.0f} minuten")
    steps = [[shutil.which("ssh"), *options, target, "rm -rf /tmp/cydes-collect && mkdir -p /tmp/cydes-collect"],
             [shutil.which("scp"), *copy, str(REPO / "bench" / "collect.py"), f"{target}:/tmp/cydes-collect/collect.py"],
             [shutil.which("ssh"), *options, target,
              # Elk argument is hierboven beperkt tot veilige tekens. sed: een CRLF van Windows eruit.
              f"sed -i 's/\\r$//' /tmp/cydes-collect/collect.py && sudo python3 /tmp/cydes-collect/collect.py --out {remote} "
              f"--repeats {repeats} --baseline {baseline}{' --writes' if writes else ''}"
              f"{'' if varied == 'vast' else f' --varied {varied}'}"]]
    with Spinner("Normaal verkeer en de aanvallen opnemen") as spinner:
        failed = next((step for step in steps if subprocess.run(step, cwd=REPO, capture_output=True).returncode != 0), None)
        spinner.done = None if failed else "Opgenomen"
    if failed:
        stop("Opnemen werkte niet.\nDraait GRFICS? ssh -p 2222 ubuntu@<adres>, dan: cd /opt/grfics && sudo docker compose ps")
    folder.mkdir(parents=True, exist_ok=True)
    with Spinner("De opname ophalen") as spinner:
        fetched = subprocess.run([shutil.which("scp"), *copy, f"{target}:{remote}/capture.pcap", f"{target}:{remote}/marks.json",
                                  str(folder)], cwd=REPO, capture_output=True).returncode == 0
        spinner.done = f"Opgehaald naar {folder.relative_to(REPO)} (niet in git)" if fetched else None
    if not fetched:
        stop(f"De opname ophalen werkte niet; hij staat nog op de GRFICS-VM in {remote}.")
    with Spinner("Omzetten naar cases") as spinner:
        built = subprocess.run([sys.executable, "-m", "bench.build", str(folder), "--out", str(dataset)], cwd=REPO,
                               capture_output=True, text=True)
        spinner.done = None if built.returncode else f"Omgezet: {dataset.relative_to(REPO)}"
    if built.returncode:
        stop("Omzetten werkte niet; de opname staat in " + str(folder.relative_to(REPO)) + "\n" + built.stderr.strip()[-500:])
    heading(f"🎉 Klaar: {dataset.relative_to(REPO)}")
    info("Regels laten schrijven en controleren: python scripts/deployment.py beleid")
    return folder
