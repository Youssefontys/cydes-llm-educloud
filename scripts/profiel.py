# Wat wil je met deze repo? De eerste vraag van deployment.py, en later te veranderen met deployment.py profiel.
#   gebruiken    eigen beleid en een eigen opname: het onderzoek, de metingen, de tests en de datasets van het
#                onderzoek verdwijnen; er blijft een voorbeeld van een beleid (data/beleid.voorbeeld.md)
#   neerzetten   alleen de omgeving neerzetten en afbreken, zonder te meten: ook de scripts om te meten verdwijnen
#   alles        alles, ook het onderzoek: om het na te lopen of verder te ontwikkelen
# In een git-kloon gebeurt dat met git sparse-checkout: de bestanden staan dan niet meer in je map, maar git ziet dat
# niet als een wijziging, git pull blijft werken, en met het profiel alles staat alles er weer. Zonder git (een zip)
# worden de bestanden echt verwijderd. bench/ blijft altijd: Terraform zet hem op de VM.

import fnmatch
import shutil
import subprocess

import deployment
from deployment import REPO, ask, stop, yes

PROFILE_FILE = REPO / ".profiel"
DESCRIPTIONS = {
    "gebruiken": "eigen beleid en een eigen opname: alleen wat je daarvoor nodig hebt",
    "neerzetten": "alleen de omgeving op Educloud neerzetten en afbreken, zonder te meten",
    "alles": "alles, ook het onderzoek, de metingen en de tests: om na te lopen of verder te ontwikkelen",
}
_RESEARCH = ["/onderzoek/", "/docs/", "/results/", "/tests/", "/data/grfics-*.json", "/data/beleid/", "/data/beleid-ai/"]
HIDE = {
    "alles": [],
    "gebruiken": _RESEARCH,
    "neerzetten": _RESEARCH + ["/data/", "/scripts/run_bench.py", "/scripts/run_rules.py", "/scripts/run_data.py",
                               "/scripts/dekking.py", "/scripts/wijzigingen.py"],
}
# Wat git niet als nieuw bestand hoeft te melden bij gebruiken: je eigen opnames en je eigen beleid.
EXCLUDE = {"gebruiken": ["/data/grfics-*.json", "/data/beleid.md"]}
_BEGIN, _END = "# >>> deployment.py profiel", "# <<< deployment.py profiel"


def current():
    """Het gekozen profiel, of None als er nog niet gekozen is."""
    try:
        name = PROFILE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return name if name in HIDE else None


def hidden(path, profile):
    """Of dit bestand (pad vanaf de root, met /) bij dit profiel verdwijnt."""
    for entry in HIDE[profile]:
        pattern = entry.strip("/")
        if entry.endswith("/"):
            if path == pattern or path.startswith(pattern + "/"):
                return True
        elif fnmatch.fnmatch(path, pattern):
            return True
    return False


def patterns(profile):
    """De regels voor git sparse-checkout (zonder cone): alles, behalve wat dit profiel verbergt."""
    return ["/*"] + [f"!{entry}" for entry in HIDE[profile]]


def _git(*args, text_in=None):
    return subprocess.run([shutil.which("git"), *args], cwd=REPO, input=text_in, capture_output=True, text=True)


def _set_exclude(profile):
    """Een eigen blok in .git/info/exclude (alleen in deze kloon, niet in git): wat dit profiel niet als nieuw meldt."""
    exclude = REPO / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
    if _BEGIN in lines and _END in lines:
        lines = lines[:lines.index(_BEGIN)] + lines[lines.index(_END) + 1:]
    if EXCLUDE.get(profile):
        lines += [_BEGIN, *EXCLUDE[profile], _END]
    exclude.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply(profile):
    """Zet de map in dit profiel. In een git-kloon met sparse-checkout, anders door echt te verwijderen."""
    if (REPO / ".git").exists() and shutil.which("git"):
        if profile == "alles":
            result = _git("sparse-checkout", "disable")
        else:
            result = _git("sparse-checkout", "set", "--no-cone", "--stdin", text_in="\n".join(patterns(profile)) + "\n")
        if result.returncode != 0:
            stop("git sparse-checkout werkte niet:\n" + result.stderr.strip())
        _set_exclude(profile)
    elif profile != "alles":
        for path in sorted(REPO.rglob("*"), reverse=True):
            relative = path.relative_to(REPO).as_posix()
            if path.is_file() and hidden(relative, profile):
                path.unlink()
            elif path.is_dir() and not any(path.iterdir()) and hidden(relative + "/x", profile):
                path.rmdir()
    PROFILE_FILE.write_text(profile + "\n", encoding="utf-8")


def run(first=False):
    git = (REPO / ".git").exists() and shutil.which("git")
    now = current()
    if not deployment.INTERACTIVE:
        if now is None:
            apply("alles")  # zonder vragen verdwijnt er niets
        return
    print("\n🧰 Wat wil je met deze repo?")
    for name, text in DESCRIPTIONS.items():
        print(f"   {name:11} {text}")
    choice = ask("🧰 Kies gebruiken, neerzetten of alles", now or "gebruiken", r"gebruiken|neerzetten|alles")
    if choice == now and not first:
        print("👌 Er verandert niets.")
        return
    if choice != "alles":
        gone = sorted({entry.strip("/") for entry in HIDE[choice]})
        print("\n🧹 Uit je map verdwijnen: " + ", ".join(gone))
        if git:
            print("   Git ziet dat niet als een wijziging, en je haalt alles terug met: python scripts/deployment.py profiel (kies alles)")
        else:
            print("   ⚠️  Dit is geen git-kloon: de bestanden worden echt verwijderd. Terug kan alleen door opnieuw te downloaden.")
        if not yes("Doorgaan?", "y" if git else "n"):
            stop("Er is niets veranderd.", icon="✋")
    apply(choice)
    print(f"\n✅ Profiel: {choice}.")
    if choice == "gebruiken":
        print("💡 Zo verder:\n"
              "   1. Kopieer data/beleid.voorbeeld.md naar data/beleid.md en schrijf daarin je beleid.\n"
              "   2. python scripts/deployment.py deploy   (met GRFICSv3: daarvan komt je eigen opname)\n"
              "   3. python scripts/deployment.py bench    (kies regels; zonder eigen opname maakt het script die eerst)\n")
    elif choice == "neerzetten":
        print("💡 Zo verder: python scripts/deployment.py deploy, en later undo.\n")
