# Zet de omgeving op Educloud neer, laat de AI regels schrijven uit je beleid, en breekt alles weer af.
# Gebruik: python scripts/deployment.py           vraagt wat je wilt doen (de eerste keer eerst: wat wil je met de repo)
#          python scripts/deployment.py omgeving  sleutels, modellen, grootte en GRFICS, dan terraform apply (was deploy)
#          python scripts/deployment.py beleid    de AI schrijft regels uit je beleid, de poort beslist, een mens leest na en
#                                                 keurt goed; daarna live meekijken, een opname controleren of de router
#          python scripts/deployment.py tests     de methodes uit het onderzoek vergelijken (alleen bij het profiel onderzoek)
#          python scripts/deployment.py undo      alles weer weg; vraagt per stap
#          python scripts/deployment.py opname    een nieuwe opname uit GRFICS (was data); beleid doet dat zelf als het moet
#          python scripts/deployment.py profiel   beleid of onderzoek: wat er in je map staat (profiel.py)
# De oude namen deploy, data en bench werken nog.
# Naar het patroon van secure-app: dit bestand is het gedeelde stuk (paden, vragen, uitvoer, stoppen, Terraform), elke
# opdracht staat in een eigen bestand (deploy.py, run_rules.py, run_bench.py, run_data.py, undo.py, profiel.py).
# Je keuzes staan in terraform/deployment.auto.tfvars.json: een volgende keer stelt het script dezelfde voor, en
# Terraform leest dat bestand vanzelf. Werkt op Windows en Linux: geen shell, alleen lijsten van argumenten.

import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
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
TFVARS = TERRAFORM / "terraform.tfvars"
# Wat er per opdracht op je laptop moet staan, en waarvoor.
NEEDS = {
    "deploy": [("terraform", "om het netwerk en de VM's op Educloud te zetten"), ("ssh", "om daarna te controleren of alles draait")],
    "bench": [("terraform", "om het adres van de VM op te vragen"), ("ssh", "om de AI op de VM te laten werken"),
              ("scp", "om de uitkomsten op te halen")],
    "data": [("terraform", "om het adres van de VM op te vragen"), ("ssh", "om de opname op de GRFICS-VM te starten"),
             ("scp", "om de opname op te halen")],
    "undo": [("terraform", "om het netwerk en de VM's weer af te breken")],
}
# Zonder terminal geen vragen, alleen de standaard en de keuzes van de vorige keer. ask() zet het uit bij EOF: lees
# het als deployment.INTERACTIVE.
INTERACTIVE = sys.stdin.isatty()

# De uitvoer van elk script heeft één vorm: een kop met een emoji, en daaronder ingesprongen regels: ✅ voor wat klaar of
# beantwoord is, ⚠️ voor wat aandacht vraagt, gewone tekst voor wat erbij hoort; 🛑 alleen als het stopt op een fout.
INDENT = "   "
# Een draaiend teken tijdens het wachten, en een beantwoorde vraag die zijn ✅-regel wordt, alleen in een echte
# terminal: in een pipe of een log gewone regels. Een Windows-console begrijpt die codes pas als je het vraagt.
FANCY = sys.stdout.isatty()
if FANCY and os.name == "nt":
    import ctypes
    _kernel = ctypes.windll.kernel32
    _handle, _mode = _kernel.GetStdHandle(-11), ctypes.c_uint32()
    FANCY = bool(_kernel.GetConsoleMode(_handle, ctypes.byref(_mode)) and _kernel.SetConsoleMode(_handle, _mode.value | 4))

# Kleine modellen die zonder GPU bruikbaar zijn; de tweede kolom is de grootte van de download. De eerste twee zijn die
# uit het onderzoek: ze schreven de regels. Of een model tool-aanroepen kent, bepaalt of native, mcp en multi (tests)
# ermee werken; controleer het op ollama.com/search?c=tools voor je een model in de vergelijking zet.
# qwen2.5:7b liep op een Medium Instance+ in multi vast op de harde timeout van 900 s (bench/runners.py): alleen met een
# grotere VM en eerst testen.
MODELS = {
    "1": ("qwen3.5:9b-q4_K_M", "6,6 GB"),
    "2": ("qwen3.5:4b-q4_K_M", "3,3 GB"),
    "3": ("qwen2.5:3b", "1,9 GB"),
    "4": ("qwen3:4b", "2,5 GB"),
    "5": ("llama3.2:3b", "2,0 GB"),
    "6": ("qwen2.5:7b", "4,7 GB"),
}
OFFERINGS = {"1": "Medium Instance", "2": "Medium Instance+", "3": "Large Instance"}
MODEL_NAME = r"[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+)?"
CIDR = r"\d{1,3}(\.\d{1,3}){3}/\d{1,2}"


# Een regel onder een kop met een teken; de regels na de eerste springen in onder de tekst.
def _item(mark, text):
    first, *rest = str(text).split("\n")
    print(f"{INDENT}{mark} {first}" + "".join(f"\n{INDENT}   {line}" if line else "\n" for line in rest), flush=True)


def heading(text):
    print(f"\n{text}", flush=True)


def ok(text):
    _item("✅", text)


def warn(text):
    _item("⚠️ ", text)


def info(text):
    _item("  ", text)


# Tekst die al zijn eigen tekens heeft (de poort, de controle, live): alleen ingesprongen onder de kop.
def block(text):
    for line in str(text).splitlines():
        print(f"{INDENT}{line}", flush=True)


# Stopt met de melding; de regels na de eerste springen in, zoals de tips wat je kunt doen.
def stop(message):
    first, *rest = message.split("\n")
    sys.exit(f"\n🛑 {first}" + "".join(f"\n{INDENT}{line}" for line in rest) + "\n")


# Laat tekst zien met een draaiend | / - \\ zolang het blok erbinnen loopt, en daarna ✅ tekst. Zet .text om het tijdens
# het wachten te veranderen, .done voor een andere ✅-tekst, of .done = None als het blok de uitkomst zelf meldt.
class Spinner:
    def __init__(self, text):
        self.text = self.done = text

    def __enter__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        if FANCY:
            self._thread.start()
        return self

    def _spin(self):
        for frame in itertools.cycle("|/-\\"):
            sys.stdout.write(f"\r\x1b[2K{INDENT}{frame}  {self.text}")
            sys.stdout.flush()
            if self._stop.wait(0.15):
                return

    def __exit__(self, kind, value, traceback):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()
        if FANCY:
            sys.stdout.write("\r\x1b[2K")
            sys.stdout.flush()
        if kind is None and self.done:
            ok(self.done)
        return False


# Een vraag onder de huidige kop, met een standaard; alleen een antwoord dat helemaal op pattern past (een lijst van
# toegestane tekens). shown vervangt wat tussen [ ] staat, labels hoe het antwoord teruggezegd wordt. In een terminal
# wordt de vraag na het antwoord zijn ✅-regel. Geen invoer (EOF) telt als geen terminal: op Windows lijkt NUL er ook een.
def ask(question, default, pattern, shown=None, labels=None, said=None):
    global INTERACTIVE
    prompt = f"{INDENT}{question} [{shown or default}]: " if shown or default else f"{INDENT}{question}: "
    while True:
        try:
            raw = input(prompt)
        except EOFError:
            print()
            INTERACTIVE = False
            return default
        answer = raw.strip() or default
        if re.fullmatch(pattern, answer):
            break
        warn("Dat kan hier niet; probeer het nog eens.")
    if FANCY:
        rows = math.ceil((len(prompt) + len(raw)) / max(shutil.get_terminal_size().columns, 1)) or 1
        sys.stdout.write("\x1b[1A\x1b[2K" * rows)
        said = said or question
        shown_answer = (labels or {}).get(answer.lower(), answer) or "-"
        ok(f"{said} {shown_answer}" if said.endswith("?") else f"{said}: {shown_answer}")
    return answer


def yes(question, default="n"):
    return ask(f"{question} (y/n)", default, r"[yYnN]", labels={"y": "ja", "n": "nee"}, said=question).lower() == "y"


# Wat al gecontroleerd is: start beleid zelf een opname, dan komt het gereedschap niet nog een keer in beeld.
_CHECKED = set()


# Stopt met een lijst van wat ontbreekt, voordat er iets gebeurt.
def check_tools(target):
    new = [(tool, why) for tool, why in NEEDS[target] if tool not in _CHECKED]
    if new:
        heading("🔍 Gereedschap")
        missing = [f"{tool}: {why}" for tool, why in new if not shutil.which(tool)]
        if missing:
            stop("Nog niet gevonden:\n" + "\n".join(missing) + "\nInstalleer wat ontbreekt en start dit script opnieuw.")
        for tool, why in new:
            ok(f"{tool}: {why}")
            _CHECKED.add(tool)
    if target != "deploy" and not TFVARS.exists():
        stop("terraform/terraform.tfvars ontbreekt: er is nog niets neergezet.\nEerst: python scripts/deployment.py omgeving")


# De keuzes van de vorige keer, of de standaard als er nog geen zijn of het bestand niet te lezen is.
def load_choices():
    defaults = {"ollama_models": "qwen3.5:9b-q4_K_M", "openllm_service_offering": "Large Instance",
                "enable_grfics": True, "ssh_cidrs": ["0.0.0.0/0"]}
    try:
        saved = json.loads(CHOICES.read_text(encoding="utf-8"))
        return {**defaults, **{k: v for k, v in saved.items() if k in defaults}}
    except (FileNotFoundError, ValueError):
        return defaults


def save_choices(choices):
    CHOICES.write_text(json.dumps(choices, indent=2) + "\n", encoding="utf-8")


# Terraform in deze terminal, met zijn eigen uitvoer en vragen. Bij Ctrl+C stopt het zelf netjes; hard afbreken zou de
# state op slot laten.
def terraform(*args):
    process = subprocess.Popen([shutil.which("terraform"), f"-chdir={TERRAFORM}", *args], cwd=REPO)
    while True:
        try:
            return process.wait() == 0
        except KeyboardInterrupt:
            warn("Wachten tot Terraform netjes gestopt is...")


def terraform_init():
    # Altijd: het is snel als alles er al staat, en na een nieuwe versie van de provider is het nodig.
    with Spinner("Terraform klaarzetten (init)") as spinner:
        result = subprocess.run([shutil.which("terraform"), f"-chdir={TERRAFORM}", "init", "-input=false"], cwd=REPO,
                                capture_output=True, text=True)
        spinner.done = None if result.returncode else "Terraform staat klaar"
    if result.returncode:
        stop("terraform init werkte niet:\n" + "\n".join(result.stderr.strip().splitlines()[-6:])
             + "\nZit je op de VPN van Fontys, en kloppen de sleutels in terraform/terraform.tfvars?")


# Opties voor ssh en scp: de sleutel uit Terraform, en accept-new: de sleutel van een nieuwe VM wordt onthouden, een
# gewijzigde sleutel van een bekende VM geweigerd.
def ssh_options():
    key = str(Path(output("ssh_private_key_path") or "~/.ssh/id_ed25519").expanduser())
    return ["-i", key, "-o", "StrictHostKeyChecking=accept-new", "-o", "ServerAliveInterval=30", "-o", "ConnectTimeout=20"]


# Eén output van Terraform als tekst; "" als hij er niet is (nog niets uitgerold).
def output(name):
    command = [shutil.which("terraform"), f"-chdir={TERRAFORM}", "output", "-raw", name]
    result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
    # Zonder de providers in terraform/.terraform weigert Terraform zelfs output (2026-12-12): dan eerst init, één keer.
    if result.returncode != 0 and "terraform init" in result.stderr:
        subprocess.run([shutil.which("terraform"), f"-chdir={TERRAFORM}", "init", "-input=false"], cwd=REPO, capture_output=True)
        result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


# Een opdracht op een VM over ssh, zonder dat de uitvoer in beeld komt: (gelukt, uitvoer). port 2222 is de GRFICS-VM.
def remote(ip, command, port=22, data=None):
    result = subprocess.run([shutil.which("ssh"), "-p", str(port), *ssh_options(), f"ubuntu@{ip}", command], cwd=REPO,
                            input=data, capture_output=True)
    return result.returncode == 0, result.stdout.decode("utf-8", "replace").strip()


if __name__ == "__main__":
    # Alleen hier: de opdrachten importeren wat hierboven staat, dus dat moet er al zijn.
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
    heading("🤖 CyDES: een kleine AI schrijft de regels voor het netwerk van een fabriek. Ik loop met je door alles;\n"
            "   Enter kiest steeds wat tussen [ ] staat.")
    # Ctrl+C: een melding in plaats van een traceback; opnieuw draaien gaat verder.
    try:
        # Vraag 1, de eerste keer: wat wil je met deze repo? (scripts/profiel.py)
        if profiel.current() is None and sys.argv[1:2] != ["profiel"]:
            profiel.run(first=True)
        if len(sys.argv) > 1:
            choice = sys.argv[1]
            heading("🧭 Wat je doet")
            ok(f"Gekozen: {choice}")
        elif INTERACTIVE:
            # Zonder omgeving op Educloud kan alleen omgeving (of undo, voor je sleutels en keuzes); beleid en tests
            # komen pas in beeld als de omgeving er staat. Typen kan altijd alles.
            if output("public_ip"):
                heading("🧭 Wat wil je doen? De omgeving staat er")
                shown = [name for name in menu if name != "omgeving"]
                default = "beleid"
            else:
                heading("🧭 Wat wil je doen? Er staat nog geen omgeving op Educloud")
                shown = [name for name in menu if name in ("omgeving", "undo")]
                default = "omgeving"
            choice = ask(", ".join(shown), default, "|".join(list(TARGETS) + list(ALIASES)), said="Gekozen")
        else:
            choice = "omgeving"
        choice = ALIASES.get(choice, choice)
        if choice == "bench" and "bench" not in TARGETS:
            choice = "beleid"
        if choice not in TARGETS:
            stop(f"Onbekende keuze: {choice!r}. Kies {', '.join(menu)}.")
        if choice == "tests":
            TARGETS["tests"].run(mode="vergelijken")
        else:
            TARGETS[choice].run()
        # Bij beleid hoort een eigen opname; zonder kan de poort niet controleren. Na omgeving dus meteen opnemen.
        if (choice == "omgeving" and profiel.current() == "beleid" and "opname" in TARGETS
                and not list((REPO / "data").glob("grfics-*.json")) and output("grfics") == "true"):
            TARGETS["opname"].run(simple=True)
    except KeyboardInterrupt:
        stop("Gestopt met Ctrl+C. Wat al gedaan was, blijft staan; opnieuw draaien gaat daar verder.")
