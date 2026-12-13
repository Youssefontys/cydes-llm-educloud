# Een nieuwe dataset uit GRFICS: opnemen bij de PLC, de scenario's uitvoeren, ophalen en omzetten. Start via
# deployment.py opname (vroeger data). De opname draait op de GRFICS-VM (bench/collect.py), het omzetten hier (bench/build.py).
# De ruwe opname komt in data/raw/<naam>/ (niet in git), de dataset in data/grfics-<naam>.json (wel in git).

import datetime
import shutil
import subprocess
import sys

import deployment
from deployment import REPO, Spinner, ask, check_tools, heading, info, ok, output, ssh_options, stop, yes


def run():
    check_tools("data")
    ip = output("public_ip")
    if not ip:
        stop("Er is nog niets neergezet (Terraform kent geen public_ip).\nEerst: python scripts/deployment.py omgeving")
    if output("grfics") != "true":
        stop("GRFICSv3 staat niet aan in deze omgeving.\npython scripts/deployment.py omgeving, en kies bij GRFICSv3 ja.")
    name, writes, repeats, baseline, varied = datetime.date.today().isoformat(), False, "3", "100", "vast"
    if deployment.INTERACTIVE:
        heading("🎲 Welke verzoeken?")
        info("vast: elk scenario steeds hetzelfde verzoek (zoals de datasets van 17-11 en 27-11)\n"
             "1, 2 of 3: per herhaling een ander verzoek, uit meerdere containers (bench/collect.py, VARIED tot VARIED3)")
        varied = ask("Welke", varied, r"vast|1|2|3", said="Verzoeken")
        heading("🏭 Eerst normaal verkeer, dan elk scenario een paar keer")
        info("kali-read (unknown_client), ews-device-id (forbidden_function), ews-out-of-map (illegal_address): deze\n"
             "drie lezen alleen. hmi-write-back (unauthorized_write) schrijft dezelfde waarde terug die er al stond: het\n"
             "proces verandert niet, maar het is wel een schrijfactie naar de PLC.")
        writes = yes("Het schrijfscenario erbij?")
        repeats = ask("Hoe vaak elk scenario", repeats, r"[1-9]\d?", said="Herhalingen")
        baseline = ask("Seconden normaal verkeer (elke 8 seconden is één geldige case)", baseline, r"[1-9]\d{1,3}",
                       said="Seconden normaal verkeer")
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
