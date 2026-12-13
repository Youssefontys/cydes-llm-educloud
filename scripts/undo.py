# Alles weer weg. Start via deployment.py undo.
# Elke stap vraagt eerst, met nee als standaard; zonder terminal gebeurt er dus niets. Educloud eerst: zonder state weet
# Terraform niet meer wat er weg moet. Wat je lokaal maakte (je beleid, opnames, goedgekeurde regels, results/), blijft.

import re
import shutil

import deployment
from deployment import CHOICES, REPO, TERRAFORM, TFVARS, check_tools, heading, info, ok, output, stop, terraform, terraform_init, yes


def run():
    check_tools("undo")
    heading("☁️  Educloud")
    ip = output("public_ip")
    if not ip:
        ok("Er staat niets dat Terraform kent")
    elif yes(f"Het netwerk en de VM's op {ip} weghalen, met de modellen en alles wat er nog op staat?"):
        terraform_init()
        heading("🏗️  Terraform: alles weghalen; typ yes als het erom vraagt")
        print()
        # Voor afbreken doet de naam van het sleutelpaar er niet toe, maar Terraform wil een waarde (zoals secure-app
        # bij destroy vaste waarden meegeeft). Een oud terraform.tfvars heeft hem soms niet.
        has_keypair = TFVARS.exists() and re.search(r'^\s*keypair\s*=\s*"[^"]+"', TFVARS.read_text(encoding="utf-8"), re.M)
        if not terraform("destroy", *([] if has_keypair else ["-var=keypair=weg"])):
            stop("terraform destroy werkte niet, of je typte geen yes; de melding staat hierboven.\n"
                 "Opnieuw draaien gaat verder waar het ophield.")
        # Alleen een cache: de providers. init haalt ze opnieuw.
        shutil.rmtree(TERRAFORM / ".terraform", ignore_errors=True)
        ok("Weg: het netwerk en de VM's bestaan niet meer op Educloud")
    heading("🔐 Lokaal")
    # Standaard nee: zonder dit bestand moet je de sleutels een volgende keer opnieuw uit Educloud halen.
    if TFVARS.exists():
        info("Je sleutels blijven staan, tenzij je ja zegt. Weg betekent: een volgende keer haal je ze opnieuw uit\n"
             "Educloud (je profiel, Generate keys). Alleen nodig als je klaar bent, of als iemand anders deze laptop gebruikt.")
    if TFVARS.exists() and yes("Ook je sleutels van Educloud weghalen (terraform/terraform.tfvars)?"):
        TFVARS.unlink()
        ok("De sleutels zijn weg; een volgende keer vraagt omgeving ze opnieuw")
    if CHOICES.exists() and yes("Ook je keuzes weghalen (modellen, grootte, GRFICS, SSH)?"):
        CHOICES.unlink()
        ok("De keuzes zijn weg")
    info(f"Wat je maakte, blijft: je beleid, opnames en goedgekeurde regels in data/, en de uitkomsten in results/\n"
         f"({REPO}).")
    heading("🎉 Klaar." + ("" if deployment.INTERACTIVE else " Zonder terminal verandert er niets: elke stap vraagt eerst."))
    info("Opnieuw neerzetten: python scripts/deployment.py omgeving")
    print()
