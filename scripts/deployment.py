# Zet de omgeving voor de benchmark op Educloud neer, draait de benchmark, en breekt alles weer af.
# Gebruik: python scripts/deployment.py           vraagt wat je wilt doen (de eerste keer eerst: wat wil je met de repo)
#          python scripts/deployment.py omgeving  modellen, grootte, GRFICS en SSH kiezen, dan terraform apply (was deploy)
#          python scripts/deployment.py beleid    de AI schrijft regels uit je beleid, de poort beslist, een mens leest na en
#                                                 keurt goed; daarna een opname controleren of de regels in de router zetten
#          python scripts/deployment.py tests     de methodes uit het onderzoek vergelijken (alleen bij het profiel onderzoek)
#          python scripts/deployment.py undo      terraform destroy
#          python scripts/deployment.py opname    een nieuwe opname uit GRFICS (was data); beleid doet dat zelf als het moet
#          python scripts/deployment.py profiel   beleid of onderzoek: wat er in je map staat (profiel.py)
# De oude namen deploy, data en bench werken nog.
# Naar het patroon van secure-app: dit bestand is het gedeelde stuk (paden, vragen, stoppen, Terraform), elke opdracht
# staat in een eigen bestand (deploy.py, run_data.py, run_bench.py met run_rules.py, undo.py).
# Je keuzes staan in terraform/deployment.auto.tfvars.json: een volgende keer stelt het script dezelfde voor, en
# Terraform leest dat bestand vanzelf. Werkt op Windows en Linux: geen shell, alleen lijsten van argumenten.

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# De opdrachten importeren wat ze delen uit dit bestand. Als script heet het __main__; zo is het onder beide namen
# dezelfde module, met dezelfde INTERACTIVE.
sys.modules.setdefault("deployment", sys.modules[__name__])

# Emoji ook als de uitvoer naar een pipe of bestand gaat: Python schrijft daar op Windows anders cp1252.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")

REPO = Path(__file__).resolve().parent.parent
TERRAFORM = REPO / "terraform"
CHOICES = TERRAFORM / "deployment.auto.tfvars.json"
NEEDS = {
    "deploy": [("terraform", "om het netwerk en de VM op Educloud te zetten")],
    "bench": [("terraform", "om het adres van de VM op te vragen"), ("ssh", "om de benchmark op de VM te starten"),
              ("scp", "om de uitkomsten op te halen")],
    "data": [("terraform", "om het adres van de VM op te vragen"), ("ssh", "om de opname op de GRFICS-VM te starten"),
             ("scp", "om de opname op te halen")],
    "undo": [("terraform", "om het netwerk en de VM weer af te breken")],
}
# Zonder terminal geen vragen: dan gelden de keuzes van de vorige keer. ask() zet het uit bij EOF.
INTERACTIVE = sys.stdin.isatty()

# Kleine modellen die zonder GPU bruikbaar zijn. De tweede kolom is de grootte van de download, niet het geheugen tijdens
# het draaien; dat meet de benchmark (qwen2.5:3b: 2,5 GB). Of een model tool-aanroepen kent, bepaalt of native, mcp en
# multi ermee werken: het onderzoek naar MCP noemt Qwen3 en Llama 3.2 met het label tools in Ollama, Gemma 3 niet.
# Controleer het op ollama.com/search?c=tools voor je een model in de vergelijking zet.
#
# qwen2.5:7b (optie 6) is NIET default: een proef op de Medium Instance+ VM (2 CPU, 12 GB) bleef qua geheugen prima
# (5,6 GB piek bij multi, tegen 10,4 GB voor 3b), maar liep in de variant multi vast op de harde timeout van 900s in
# ollama() (bench/runners.py): één aanroep kwam na 36+ minuten nog niet terug, geen oordeel. Te traag (1,75 tok/s) voor
# de huidige opzet van de duurdere varianten; alleen gebruiken met een hogere --num-ctx/timeout en eerst testen.
MODELS = {
    "1": ("qwen2.5:3b", "1,9 GB"),
    "2": ("qwen3:1.7b", "1,4 GB"),
    "3": ("qwen3:4b", "2,5 GB"),
    "4": ("llama3.2:3b", "2,0 GB"),
    "5": ("llama3.2:1b", "1,3 GB"),
    "6": ("qwen2.5:7b", "4,7 GB"),
}
OFFERINGS = {"1": "Medium Instance", "2": "Medium Instance+", "3": "Large Instance"}
MODEL_NAME = r"[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+)?"
CIDR = r"\d{1,3}(\.\d{1,3}){3}/\d{1,2}"


def stop(message, icon="❌"):
    sys.exit(f"\n{icon} {message}\n\n🛑 Gestopt.\n")


# Een vraag met een standaard; alleen een antwoord dat helemaal op pattern past.
# Geen invoer (EOF) telt als geen terminal: op Windows lijkt NUL er ook een.
def ask(question, default, pattern):
    global INTERACTIVE
    while True:
        try:
            answer = input(f"{question} [{default}]: ").strip() or default
        except EOFError:
            print()
            INTERACTIVE = False
            return default
        if re.fullmatch(pattern, answer):
            return answer
        print("🤔 Dat antwoord ken ik niet; probeer het nog eens.")


def yes(question, default="n"):
    return ask(f"{question} (y/n)", default, r"[yYnN]").lower() == "y"


# Stopt met een lijst van wat ontbreekt, voordat er iets gebeurt.
def check_tools(target):
    print("🔍 Kijken of alles er is...")
    missing = [f"   ❓ {tool}: {why}" for tool, why in NEEDS[target] if not shutil.which(tool)]
    if missing:
        stop("Nog niet gevonden:\n" + "\n".join(missing) + "\n   💡 Installeer wat ontbreekt en start dit script opnieuw.")
    for tool, why in NEEDS[target]:
        print(f"   ✅ {tool}: {why}")
    if not (TERRAFORM / "terraform.tfvars").exists():
        stop("terraform/terraform.tfvars ontbreekt.\n"
             "   💡 Kopieer terraform/terraform.tfvars.example en vul je sleutels van Educloud, de zone, het template en je\n"
             "      SSH-sleutelpaar in.")


# De keuzes van de vorige keer, of de standaard als er nog geen zijn of het bestand niet te lezen is.
def load_choices():
    defaults = {"ollama_models": "qwen2.5:3b", "openllm_service_offering": "Medium Instance+", "enable_grfics": True,
                "ssh_cidrs": ["0.0.0.0/0"]}
    try:
        saved = json.loads(CHOICES.read_text(encoding="utf-8"))
        return {**defaults, **{k: v for k, v in saved.items() if k in defaults}}
    except (FileNotFoundError, ValueError):
        return defaults


def save_choices(choices):
    CHOICES.write_text(json.dumps(choices, indent=2) + "\n", encoding="utf-8")


# Terraform met zijn eigen uitvoer en vragen; Ctrl+C gaat naar Terraform, dat netjes stopt en de state bewaart.
def terraform(*args):
    process = subprocess.Popen([shutil.which("terraform"), f"-chdir={TERRAFORM}", *args], cwd=REPO)
    while True:
        try:
            return process.wait() == 0
        except KeyboardInterrupt:
            print("\n⏳ Wachten tot Terraform netjes gestopt is; nog een keer Ctrl+C breekt het hard af...")


def terraform_init():
    # Altijd: het is snel als alles er al staat, en na een nieuwe versie van de provider is het nodig.
    if not terraform("init", "-input=false"):
        stop("terraform init werkte niet; de melding staat hierboven.\n"
             "   💡 Zit je op de VPN van Fontys, en kloppen de sleutels in terraform/terraform.tfvars?")


# Opties voor ssh en scp: de sleutel uit Terraform, en accept-new: de sleutel van een nieuwe VM wordt onthouden, een
# gewijzigde sleutel van een bekende VM geweigerd.
def ssh_options():
    key = str(Path(output("ssh_private_key_path") or "~/.ssh/id_ed25519").expanduser())
    return ["-i", key, "-o", "StrictHostKeyChecking=accept-new", "-o", "ServerAliveInterval=30"]


# Eén output van Terraform als tekst; "" als hij er niet is (nog niets uitgerold).
def output(name):
    command = [shutil.which("terraform"), f"-chdir={TERRAFORM}", "output", "-raw", name]
    result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
    # Zonder de providers in terraform/.terraform weigert Terraform zelfs output (2026-12-12): dan eerst init, één keer.
    if result.returncode != 0 and "terraform init" in result.stderr:
        subprocess.run([shutil.which("terraform"), f"-chdir={TERRAFORM}", "init", "-input=false"], cwd=REPO, capture_output=True)
        result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


if __name__ == "__main__":
    import importlib

    import profiel

    # Het menu, in de volgorde waarin je het gebruikt; undo staat los. Alleen wat er is: bij het profiel beleid
    # ontbreekt tests. opname en bench (het oude menu-woord: regels of vergelijken) kun je meegeven.
    MENU = (("omgeving", "deploy"), ("beleid", "run_rules"), ("tests", "run_bench"), ("undo", "undo"))
    EXTRA = (("opname", "run_data"), ("bench", "run_bench"))
    ALIASES = {"deploy": "omgeving", "data": "opname"}
    TARGETS = {name: importlib.import_module(module) for name, module in MENU + EXTRA
               if (Path(__file__).parent / f"{module}.py").exists()}
    TARGETS["profiel"] = profiel
    menu = [name for name, _ in MENU if name in TARGETS]
    print("\n🤖 CyDES: een kleine AI laat de regels schrijven voor het netwerk van een fabriek, op Educloud")
    print("👋 Ik loop met je door de vragen. Enter kiest wat tussen [ ] staat.\n")
    try:
        # Vraag 1, de eerste keer: wat wil je met deze repo? (scripts/profiel.py)
        if profiel.current() is None and sys.argv[1:2] != ["profiel"]:
            profiel.run(first=True)
        if len(sys.argv) > 1:
            choice = sys.argv[1]
        elif INTERACTIVE:
            print("🧭 " + " → ".join(name for name in menu if name != "undo") + ", en los daarvan undo")
            choice = ask(f"🧭 Wat wil je doen? {', '.join(menu)}", "beleid" if output("public_ip") else "omgeving",
                         "|".join(list(TARGETS) + list(ALIASES)))
        else:
            choice = "omgeving"
        choice = ALIASES.get(choice, choice)
        if choice == "bench" and "bench" not in TARGETS:
            choice = "beleid"
        if choice not in TARGETS:
            stop(f"Onbekende keuze: {choice!r}. Kies {', '.join(menu)}.", icon="🤔")
        if choice == "tests":
            TARGETS["tests"].run(mode="vergelijken")
        else:
            TARGETS[choice].run()
        # Bij beleid hoort een eigen opname; zonder kan de poort niet controleren. Na omgeving dus meteen opnemen.
        if (choice == "omgeving" and profiel.current() == "beleid" and "opname" in TARGETS
                and not list((REPO / "data").glob("grfics-*.json")) and output("grfics") == "true"):
            print("\n📼 Je hebt nog geen eigen opname; die maak ik nu, zodat de regels straks gecontroleerd kunnen worden.")
            TARGETS["opname"].run()
    except KeyboardInterrupt:
        stop("Gestopt met Ctrl+C. Wat al gedaan was blijft staan; opnieuw draaien gaat daar verder.", icon="✋")
