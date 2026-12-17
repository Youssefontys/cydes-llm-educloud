# De omgeving op Educloud: de sleutels (één keer), de keuzes, terraform apply, en daarna controleren of alles draait.
# Start via deployment.py omgeving.
# - De sleutels van Educloud komen in terraform/terraform.tfvars, alleen leesbaar voor jou, nooit in git, en nooit in
#   beeld: het script vraagt ze onzichtbaar en laat alleen toegestane tekens toe.
# - Daarna test het de verbinding met Educloud (zoals secure-app eerst kijkt of je bij Azure bent ingelogd), en haalt het
#   je SSH-sleutelparen op: het kiest het paar dat bij je lokale sleutel hoort, zodat er niets van jou in de repo staat.
# - Na terraform apply kijkt het script zelf: antwoordt Ollama met de gekozen modellen, staat de benchmark klaar, draait
#   GRFICS met zijn containers, en draait Suricata in de router (voor de keuze router bij beleid).

import base64
import getpass
import hashlib
import hmac
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import deployment
from deployment import (CIDR, MODEL_NAME, MODELS, OFFERINGS, TERRAFORM, TFVARS, Spinner, ask, check_tools, heading, info,
                        load_choices, ok, output, remote, save_choices, ssh_options, stop, terraform, terraform_init, warn,
                        yes)

# Sleutels van CloudStack zijn base64url; meer tekens laten we niet toe, zodat er niets anders in het bestand kan komen.
KEY = r"[A-Za-z0-9_-]{20,200}"
SECRETS = {"cloudstack_api_key": "API key", "cloudstack_secret_key": "Secret key"}


def _values(text):
    return dict(re.findall(r'^\s*(\w+)\s*=\s*"([^"]*)"', text, re.M))


def _set(text, name, value):
    """Zet name = "value" in de tekst van terraform.tfvars. value past op een lijst van toegestane tekens."""
    text, found = re.subn(rf'^(\s*{name}\s*=\s*)"[^"]*"', lambda m: f'{m.group(1)}"{value}"', text, flags=re.M)
    return text if found else text.rstrip("\n") + f'\n{name} = "{value}"\n'


# Alleen de eigenaar mag het lezen (0600), al voor het schrijven. Op Windows zet chmod alleen alleen-lezen uit of aan.
def _write_tfvars(text):
    TFVARS.touch(mode=0o600, exist_ok=True)
    TFVARS.chmod(0o600)
    TFVARS.write_text(text, encoding="utf-8", newline="")


def cloudstack(api, key, secret, command, **extra):
    """Een ondertekende vraag aan de API van CloudStack (Educloud): de antwoorden als dict. Gooit HTTPError bij foute
    sleutels en URLError zonder verbinding (de VPN)."""
    params = {"command": command, "response": "json", "apiKey": key, **extra}
    query = "&".join(f"{k}={urllib.parse.quote(v, safe='')}" for k, v in sorted(params.items(), key=lambda item: item[0].lower()))
    signature = base64.b64encode(hmac.new(secret.encode(), query.lower().encode(), hashlib.sha1).digest()).decode()
    with urllib.request.urlopen(f"{api}?{query}&signature={urllib.parse.quote(signature, safe='')}", timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def fingerprint(private_key):
    """De vingerafdruk (MD5, zoals Educloud hem toont) van de publieke sleutel naast deze private sleutel, of None."""
    try:
        blob = base64.b64decode(Path(f"{private_key}.pub").read_text(encoding="utf-8").split()[1])
    except (OSError, IndexError, ValueError):
        return None
    digest = hashlib.md5(blob).hexdigest()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def _ask_secrets(text, names):
    info("Maak ze in Educloud (op de VPN): je profiel rechtsboven, Generate keys. Ze blijven onzichtbaar en komen\n"
         "alleen in terraform/terraform.tfvars, nooit in git.")
    for name in names:
        while not re.fullmatch(KEY, value := getpass.getpass(f"{deployment.INDENT}{SECRETS[name]} (onzichtbaar): ").strip()):
            warn("Dat lijkt geen sleutel van Educloud; probeer het nog eens.")
        ok(f"{SECRETS[name]}: ingevuld (niet getoond)")
        # De waarde past op de lijst van toegestane tekens, dus kan hij niets anders in het bestand veranderen.
        text = _set(text, name, value)
    return text


# Vult de sleutels in terraform.tfvars in als ze ontbreken (onzichtbaar), test de verbinding met Educloud, en kiest het
# SSH-sleutelpaar: het paar in Educloud dat bij je lokale sleutel hoort.
def ensure_tfvars():
    heading("🔐 Sleutels van Educloud (terraform/terraform.tfvars)")
    text = TFVARS.read_text(encoding="utf-8") if TFVARS.exists() else (TERRAFORM / "terraform.tfvars.example").read_text(encoding="utf-8")
    missing = [name for name in SECRETS if not _values(text).get(name)]
    if not missing:
        ok("Staan er al (worden niet getoond)")
    elif not deployment.INTERACTIVE:
        stop(f"Nog niet ingevuld: {', '.join(missing)}.\nDraai dit in een terminal, of vul terraform/terraform.tfvars zelf in "
             "(zie terraform.tfvars.example).")
    else:
        text = _ask_secrets(text, missing)

    heading("🔌 Verbinding met Educloud")
    for attempt in range(3):
        values = _values(text)
        api = values.get("cloudstack_api_url") or "https://educloud.fontysict.nl/client/api"
        with Spinner("Je sleutels testen") as spinner:
            try:
                pairs = cloudstack(api, values["cloudstack_api_key"], values["cloudstack_secret_key"],
                                   "listSSHKeyPairs")["listsshkeypairsresponse"].get("sshkeypair", [])
                error = None
            except urllib.error.HTTPError as failure:
                pairs, error = None, failure.code
            except (urllib.error.URLError, TimeoutError, OSError):
                stop("Geen verbinding met Educloud.\nStaat de VPN van Fontys aan?")
            spinner.done = "Verbonden: je sleutels werken" if error is None else None
        if error is None:
            break
        if not deployment.INTERACTIVE or attempt == 2:
            stop(f"Educloud weigert je sleutels (HTTP {error}).\nMaak nieuwe in je profiel (Generate keys) en vul ze in terraform/terraform.tfvars in.")
        warn(f"Educloud weigert deze sleutels (HTTP {error}); vul ze opnieuw in.")
        text = _ask_secrets(text, list(SECRETS))
    _write_tfvars(text)

    key = Path(values.get("ssh_private_key_path") or "~/.ssh/id_ed25519").expanduser()
    if not key.exists():
        warn(f"De private SSH-sleutel {key} bestaat niet; maak hem met ssh-keygen -t ed25519, of zet het juiste pad in\n"
             "terraform/terraform.tfvars (ssh_private_key_path).")
    mine = fingerprint(key)
    names = [p["name"] for p in pairs]
    matching = [p["name"] for p in pairs if mine and p.get("fingerprint") == mine]
    current = values.get("keypair")
    if not names:
        stop("Er staat nog geen SSH-sleutelpaar in Educloud.\nMaak er een onder Compute, SSH key pairs, en plak daar de inhoud van "
             f"{key}.pub in.")
    if current in names:
        ok(f"SSH-sleutelpaar: {current}" + ("   (hoort bij je lokale sleutel)" if current in matching else ""))
        if mine and current not in matching:
            warn(f"Dat sleutelpaar hoort niet bij {key}; " + (f"wel bij: {', '.join(matching)}" if matching else
                 "geen enkel paar in Educloud hoort erbij") + ". Dan kom je straks niet in de VM's.")
        return
    default = (matching or names)[0]
    if deployment.INTERACTIVE and len(names) > 1:
        info("Je sleutelparen in Educloud:\n" + "\n".join(f"{n}" + ("   (hoort bij je lokale sleutel)" if n in matching else "")
                                                       for n in names))
        choice = ask("Welk sleutelpaar", default, "|".join(re.escape(n) for n in names), said="SSH-sleutelpaar")
    else:
        choice = default
        ok(f"SSH-sleutelpaar: {choice}" + ("   (hoort bij je lokale sleutel)" if choice in matching else ""))
    if mine and choice not in matching:
        warn(f"Dat sleutelpaar hoort niet bij {key}; dan kom je straks niet in de VM's.")
    _write_tfvars(_set(text, "keypair", choice))


# Meer dan één model kan: elk schrijft zijn eigen regels. Nummers uit de lijst, of zelf een naam zoals Ollama die kent.
def pick_models(current):
    heading("🧠 Welke modellen moet Ollama ophalen? Zonder GPU, dus klein houden")
    info("\n".join(f"{key}  {name:20} {size}" for key, (name, size) in MODELS.items())
         + "\nCorrect of snel: de 9B (1) was in het onderzoek het betrouwbaarst (7 van 7 teksten foutloos), maar doet\n"
           "ongeveer 4,5 minuut over een regelset; de 4B (2) ongeveer 2,5 minuut, en zat vaker mis (de poort vangt dat).\n"
           "Beide (1,2): elk schrijft regels en je ziet het verschil; de eerste goedgekeurde telt.\n"
           "Meerdere: nummers of namen met komma's ertussen, bijvoorbeeld 1,2 of 1,mistral:7b")
    answer = ask("Welke", current, rf"(\d|{MODEL_NAME})(,(\d|{MODEL_NAME}))*", said="Modellen")
    names = [MODELS[part][0] if part in MODELS else part for part in answer.split(",")]
    if unknown := [n for n in names if re.fullmatch(r"\d+", n)]:
        stop(f"Nummer {', '.join(unknown)} staat niet in de lijst.")
    return ",".join(dict.fromkeys(names))


def pick_offering(current):
    heading("💻 Welke grootte voor de VM met Ollama? Het geheugen bepaalt welk model past")
    info("\n".join(f"{key}  {name}" for key, name in OFFERINGS.items())
         + "\nDe quota van Educloud gelden voor je hele account: een andere VM van jou kan al ruimte gebruiken.")
    default = next((k for k, v in OFFERINGS.items() if v == current), "3")
    return OFFERINGS[ask("Welke", default, rf"[{''.join(OFFERINGS)}]", said="Grootte",
                         labels={k.lower(): v for k, v in OFFERINGS.items()})]


QUOTA = {"memory": "geheugen", "cpu": "processors", "vm": "VM's"}


def _amount(kind, value):
    if value == float("inf"):
        return "onbeperkt"
    if kind == "memory":
        return f"{value / 1024:.1f}".removesuffix(".0").replace(".", ",") + " GB"
    return f"{value:g}"


def _quota(account, kind, field):
    value = account.get(f"{kind}{field}")
    return float("inf") if str(value).lower() == "unlimited" else float(value)


def quota_short(account, offerings):
    """Wat er tekortkomt op het account (listAccounts) voor nieuwe VM's met deze offerings (listServiceOfferings):
    een tekst per tekort, leeg als het past."""
    need = {"memory": sum(o["memory"] for o in offerings), "cpu": sum(o["cpunumber"] for o in offerings),
            "vm": len(offerings)}
    return [f"{QUOTA[kind]}: nodig {_amount(kind, amount)}, vrij {_amount(kind, _quota(account, kind, 'available'))} "
            f"(van {_amount(kind, _quota(account, kind, 'limit'))})"
            for kind, amount in need.items() if amount > _quota(account, kind, "available")]


# De quota van Educloud gelden voor je hele account. Zonder deze controle maakt terraform apply eerst het netwerk, en
# faalt het pas bij de VM's (2026-12-17: de demo uit een andere map draaide nog, 38 van 40 GB in gebruik).
def check_quota(choices):
    heading("📦 Ruimte op Educloud")
    wanted = [choices["openllm_service_offering"]]
    values = _values(TFVARS.read_text(encoding="utf-8"))
    if choices["enable_grfics"]:
        wanted.append(values.get("grfics_service_offering") or "Large Instance")
    # VM's die er al staan, kosten niets extra; de eerste in vm_ids is de VM met Ollama.
    wanted = wanted[len([i for i in output("vm_ids").split(",") if i]):]
    if not wanted:
        ok("De VM's staan er al")
        return
    api = values.get("cloudstack_api_url") or "https://educloud.fontysict.nl/client/api"
    key, secret = values["cloudstack_api_key"], values["cloudstack_secret_key"]
    with Spinner("Je quota nakijken") as spinner:
        try:
            account = cloudstack(api, key, secret, "listAccounts")["listaccountsresponse"]["account"][0]
            sizes = {o["name"]: o for o in cloudstack(api, key, secret, "listServiceOfferings")
                     ["listserviceofferingsresponse"].get("serviceoffering", [])}
            short = quota_short(account, [sizes[name] for name in wanted])
            mine = cloudstack(api, key, secret, "listVirtualMachines")["listvirtualmachinesresponse"].get("virtualmachine", [])
        except (urllib.error.URLError, OSError, KeyError, IndexError, TypeError, ValueError):
            spinner.done = None
            warn("Ik kon je quota niet nakijken; terraform probeert het gewoon.")
            return
        spinner.done = None
    if short:
        stop("Te weinig ruimte op Educloud voor " + " en ".join(wanted) + ":\n" + "\n".join(short) + "\n"
             + ("Al van jou: " + ", ".join(f"{m['name']} ({_amount('memory', m.get('memory', 0))})" for m in mine) + "\n"
                if mine else "")
             + "Draait er nog een omgeving uit een andere map? Breek die daar af met: python scripts/deployment.py undo\n"
               "Of kies een kleinere VM, of verwijder in Educloud een VM die je niet meer gebruikt (stilzetten telt nog mee).")
    ok(f"Past: nodig {_amount('memory', sum(sizes[n]['memory'] for n in wanted))} geheugen, vrij "
       f"{_amount('memory', _quota(account, 'memory', 'available'))} (van {_amount('memory', _quota(account, 'memory', 'limit'))})")


# Nieuwe VM's op een oud adres hebben nieuwe SSH-sleutels. Het adres staat dan met de sleutels van de vorige VM's in
# known_hosts, en ssh weigert (2026-12-16: daardoor gaf de controle hierna vier waarschuwingen). Zijn dit andere VM's dan
# voor terraform apply, dan gaan die oude sleutels eruit; accept-new onthoudt bij de eerste verbinding de nieuwe.
def forget_old_host_keys(before):
    after, ip = output("vm_ids"), output("public_ip")
    if not ip or not after or after == before:
        return
    for host in (ip, f"[{ip}]:2222"):
        subprocess.run([shutil.which("ssh-keygen") or "ssh-keygen", "-R", host], capture_output=True)
    heading("🔑 Nieuwe VM's")
    ok(f"De oude SSH-sleutels voor {ip} zijn uit known_hosts gehaald; de nieuwe worden bij de eerste verbinding onthouden")


# Kijkt na terraform apply of alles echt draait; meldt wat niet goed is, maar stopt niet.
def check_running(choices):
    heading("🩺 Draait alles?")
    ip = output("public_ip")
    for port, name in ((22, "de VM met Ollama"), *(((2222, "de GRFICS-VM"),) if choices["enable_grfics"] else ())):
        result = subprocess.run([shutil.which("ssh"), "-p", str(port), *ssh_options(), "-o", "BatchMode=yes", f"ubuntu@{ip}", "true"],
                                capture_output=True, text=True)
        if result.returncode != 0:
            reason = (result.stderr.strip().splitlines() or ["onbekend"])[-1]
            warn(f"Ik kom niet bij {name} (ssh -p {port} ubuntu@{ip}): {reason}\n"
                 + ("Het adres staat met een oude sleutel in known_hosts: ssh-keygen -R " + (ip if port == 22 else f"[{ip}]:2222")
                    if "verification failed" in reason or "IDENTIFICATION HAS CHANGED" in result.stderr else
                    "Staat de VPN aan? De VM's kunnen ook nog opstarten; probeer het over een minuut opnieuw."))
            return
    with Spinner("Ollama op de VM") as spinner:
        _, tags = remote(ip, "curl -s localhost:11434/api/tags")
        spinner.done = None
    try:
        names = {m["name"] for m in json.loads(tags)["models"]}
    except (ValueError, KeyError, TypeError):
        names = None
    wanted = [m for m in choices["ollama_models"].split(",") if m]
    if names is None:
        warn(f"Ollama antwoordt niet. Kijk met: ssh ubuntu@{ip} 'systemctl status ollama'")
    elif missing := [m for m in wanted if m not in names and f"{m}:latest" not in names]:
        warn(f"Ollama draait, maar mist: {', '.join(missing)}. Ophalen op de VM: ollama pull <model>")
    else:
        ok(f"Ollama draait, met {', '.join(wanted)}")
    with Spinner("De benchmark op de VM") as spinner:
        ready, _ = remote(ip, "cd /opt/cydes && venv/bin/python -c 'import bench.rules'")
        spinner.done = "De benchmark staat klaar in /opt/cydes" if ready else None
    if not ready:
        warn(f"De benchmark staat niet klaar in /opt/cydes. Kijk met: ssh ubuntu@{ip}")
    if not choices["enable_grfics"]:
        return
    with Spinner("GRFICSv3 op de tweede VM") as spinner:
        _, names_out = remote(ip, "sudo docker ps --format '{{.Names}}'", port=2222)
        spinner.done = None
    missing = sorted({"plc", "router", "HMI", "EWS", "kali", "simulation"} - set(names_out.split()))
    if missing:
        warn(f"In GRFICS draaien niet: {', '.join(missing)}. Kijk met: ssh -p 2222 ubuntu@{ip}, dan: cd /opt/grfics && sudo docker compose ps")
    else:
        ok("GRFICSv3 draait: PLC, HMI, werkstation, router, Kali en de simulatie")
    if remote(ip, "sudo docker exec router suricatasc -c uptime", port=2222)[0]:
        ok("Suricata draait in de router (voor de keuze router bij beleid)")
    else:
        warn("Suricata draait niet in de router; de keuze router bij beleid werkt dan niet")


def run():
    check_tools("deploy")
    ensure_tfvars()
    choices = load_choices()
    if deployment.INTERACTIVE:
        choices["ollama_models"] = pick_models(choices["ollama_models"])
    if deployment.INTERACTIVE:
        choices["openllm_service_offering"] = pick_offering(choices["openllm_service_offering"])
    if deployment.INTERACTIVE:
        heading("🏭 GRFICSv3: een nagebootste fabriek met een PLC, een tweede grote VM")
        info("Daar komt je opname vandaan (de controle voor de poort), en daar kijkt live meekijken mee. Zonder GRFICS\n"
             "werkt alleen tests, op een dataset die er al is.")
        choices["enable_grfics"] = yes("GRFICSv3 erbij?", "y" if choices["enable_grfics"] else "n")
    if deployment.INTERACTIVE:
        heading("🔐 Wie mag bij SSH? (de VM's zijn alleen via de VPN bereikbaar)")
        info("Geef je eigen adres op de VPN of het bereik van de VPN, bijvoorbeeld 10.8.0.0/16; 0.0.0.0/0 is iedereen die\n"
             "het adres kan bereiken.")
        choices["ssh_cidrs"] = ask("Welk bereik (meerdere met komma's)", ",".join(choices["ssh_cidrs"]), rf"{CIDR}(,{CIDR})*",
                                   said="SSH vanaf").split(",")
    # Nog steeds interactief: er was echt een antwoord op elke vraag, dus de keuzes mogen bewaard worden.
    if deployment.INTERACTIVE or not deployment.CHOICES.exists():
        save_choices(choices)

    heading("📋 Wat er komt")
    ok(f"Modellen: {choices['ollama_models']}")
    ok(f"VM met Ollama: {choices['openllm_service_offering']}")
    ok(f"GRFICSv3: {'ja' if choices['enable_grfics'] else 'nee'}")
    ok(f"SSH vanaf: {', '.join(choices['ssh_cidrs'])}")
    if "0.0.0.0/0" in choices["ssh_cidrs"]:
        warn("SSH staat open voor iedereen die het adres kan bereiken (iedereen op de VPN); alleen je sleutel houdt een\n"
             "ander buiten. Op GRFICS draaien een bewust kwetsbare fabriek en een Kali.")
    check_quota(choices)
    heading("🏗️  Terraform")
    terraform_init()
    info("Terraform laat eerst zien wat het gaat doen, en begint pas als je yes typt. De eerste keer duurt het\n"
         "ongeveer 10 minuten, met het ophalen van de modellen.")
    print()
    vms_before = output("vm_ids")
    # Zonder terminal kan niemand yes typen; dan alleen met de keuzes die al bewaard waren.
    if not terraform("apply", *([] if deployment.INTERACTIVE else ["-auto-approve", "-input=false"])):
        stop("terraform apply werkte niet, of je typte geen yes; de melding staat hierboven.\n"
             "Staat er 'Maximum amount of resources', dan is je quotum op Educloud vol: breek af wat je niet gebruikt.\n"
             "Opnieuw draaien gaat verder waar het ophield.")
    forget_old_host_keys(vms_before)
    check_running(choices)
    heading(f"🎉 Klaar! De VM met Ollama staat op {output('public_ip')}")
    info("Regels laten schrijven uit je beleid: python scripts/deployment.py beleid\n"
         "Alles weer weg, zodat het geen capaciteit kost: python scripts/deployment.py undo")
    print()
