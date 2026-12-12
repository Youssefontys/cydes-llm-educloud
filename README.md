# CyDES: een kleine AI laat de regels schrijven voor het netwerk van een fabriek

Een klein taalmodel, zonder GPU op Fontys Educloud, zet een beveiligingsbeleid in gewone taal om in regels. Een gewoon
programma controleert daarmee het Modbus-verkeer van een nagebootste fabriek (GRFICSv3). Een vaste poort, zonder AI,
beslist of de regels automatisch goedgekeurd worden of dat een mens ze naleest.

Dit is de uitkomst van een onderzoek (Fontys ICT, semester 6, Cyber Security Advanced) naar de vraag: *kan een LLM met
beperkte middelen een validatietaak in security uitvoeren, en hoe?*

- **Zelf het verkeer beoordelen** lukt een kleine AI niet betrouwbaar: hooguit ongeveer twee derde goed, en hele soorten
  aanvallen mist hij. Hulpmiddelen, MCP of een tweede AI veranderen dat niet.
- **De regels schrijven** lukt wel: uit een nette beleidstekst 6 van de 6 keer foutloos. Uit een rommelige tekst gaat
  het vaker mis, maar met de poort erachter kwam in de concluderende meting geen enkele foute regelset ongezien door
  (11 van de 18 automatisch goedgekeurd, alle 7 foute naar een mens).

Het onderzoek zelf, met alle metingen en opties, staat in [onderzoek/](onderzoek/README.md).

## Wat wil je met deze repo?

Dat is de eerste vraag van `python scripts/deployment.py`. Je map bevat daarna alleen wat je nodig hebt; later
veranderen kan met `python scripts/deployment.py profiel`.

| Profiel | Voor wie | Wat er in je map staat |
|---|---|---|
| `beleid` | Je wilt je eigen beleid laten omzetten in regels, op je eigen opname | `bench/`, `scripts/`, `terraform/` en een voorbeeldbeleid (`data/beleid.voorbeeld.md`). Het onderzoek, de metingen, de tests en de datasets van het onderzoek verdwijnen |
| `omgeving` | Je wilt alleen de omgeving op Educloud, zonder te meten | Alleen wat nodig is om neer te zetten en af te breken |
| `onderzoek` | Je wilt het onderzoek nalopen of verder ontwikkelen | Alles |

In een git-kloon verdwijnen de bestanden met `git sparse-checkout`: git ziet dat niet als een wijziging, `git pull`
blijft werken, en met het profiel `onderzoek` staat alles er weer. Zonder git (een zip) worden ze echt verwijderd.

## Zo gebruik je de repo, stap voor stap

### 0. Wat je nodig hebt

Een Fontys-account met Educloud, de VPN van Fontys (zonder VPN geeft `ssh` een time-out), Git, Python 3.12 of nieuwer
(alleen de standaardbibliotheek), Terraform en OpenSSH.

### 1. Klonen

```bash
git clone https://github.com/Youssefontys/cydes-llm-educloud.git
cd cydes-llm-educloud
```

### 2. Sleutels van Educloud

1. Zet de VPN aan en log in op `https://educloud.fontysict.nl`.
2. Open je profiel (rechtsboven) en kies *Generate keys*: je krijgt een *API key* en een *Secret key*.
3. Maak lokaal een SSH-sleutel als je die nog niet hebt (`ssh-keygen -t ed25519`). Plak de inhoud van
   `~/.ssh/id_ed25519.pub` in Educloud bij *Compute* → *SSH key pairs* → *Create a SSH key pair*, en onthoud de naam.
4. Kopieer `terraform/terraform.tfvars.example` naar `terraform/terraform.tfvars` en vul de twee sleutels en de naam van
   je sleutelpaar in. Dat bestand komt nooit in git.

### 3. Kiezen en neerzetten

```bash
python scripts/deployment.py
```

Eerst kies je het profiel, daarna `deploy`. Het script vraagt welke modellen (advies: `qwen3.5:4b-q4_K_M` en
`qwen3.5:9b-q4_K_M`), welke servergrootte (advies: Large Instance), of GRFICSv3 erbij moet (ja: daar komt je opname
vandaan) en wie bij SSH mag. Terraform laat zien wat het gaat doen en begint pas als je `yes` typt. Dat duurt ongeveer
10 minuten.

Bij het profiel `beleid` maakt het script daarna meteen je eigen opname in GRFICS: eerst normaal verkeer, dan een
paar aanvallen. Die opname is de controle waarop de poort de regels test. Later nog een opname maken kan met
`python scripts/deployment.py data`.

### 4. Je beleid

Kopieer `data/beleid.voorbeeld.md` naar `data/beleid.md` en schrijf daarin je beleid, in gewone taal: welke apparaten
met elkaar mogen praten, met welke function codes, binnen welke registers, en wie mag schrijven. Het beleid gaat over
het netwerk van GRFICSv3 (zie de bekende verbeterpunten).

### 5. Regels laten schrijven

```bash
python scripts/deployment.py bench
```

Kies `regels`. Het script neemt `data/beleid.md` als het er is, je opname als controle, de modellen op de VM, en als
vorige versie de laatst goedgekeurde regels (`data/regels.goedgekeurd.json`; de eerste keer zijn er geen). Elk model
schrijft één regelset, met hooguit drie keer herstellen als de regels fouten maken op de controle. De poort beslist:

| Stap | De vraag |
|---|---|
| Controle | Beoordelen de regels je opname helemaal goed? Zo niet, dan staan de fouten erbij |
| Dekking | Staan de regels dingen toe die je normale verkeer nooit doet, en zijn dat dezelfde als in de vorige versie? |
| Wijzigingen | Wat is er ruimer en wat strenger dan in de vorige versie? |

Alle drie goed: automatisch goedgekeurd. Anders ben jij aan de beurt. Het script laat de regels zien als lijst per
apparaat, met ⚠ bij wat je moet nalezen:

```
PLC 192.168.95.2
   HMI 192.168.90.107 mag verbinden, alleen lezen
   192.168.90.6 mag verbinden, lezen en schrijven   ⚠ normaal verkeer doet dit nooit; nieuw ten opzichte van de vorige versie
   engineering workstation 192.168.95.5 mag verbinden, lezen en schrijven   ⚠ normaal verkeer doet dit nooit
   function codes 1, 3, 4, 5, 6, 15, 16   ⚠ 5, 6, 15, 16: normaal verkeer doet dit nooit
   coils 0 tot en met 40
```

Daarna vraagt het of je de regels goedkeurt. Zeg je ja, dan komen ze in `data/regels.goedgekeurd.json`, met wie ze
goedkeurde, wanneer, en uit welk beleid; een kopie gaat naar `data/goedgekeurd/`. De volgende keer zijn dat de vorige
versie, en lees je alleen wat er verandert. De eerste keer is er geen vorige versie: dan lees je de hele lijst één keer
na. Regels die de controle niet halen, kun je niet goedkeuren; maak dan het beleid duidelijker en probeer opnieuw.

Dit werkt helemaal in de terminal, dus ook via SSH op een VM. Zonder `deployment.py` kan ook:

```bash
python -m bench.poort results/<naam>-<model>.json --guard data/grfics-<opname>.json --previous data/regels.goedgekeurd.json
```

### 6. Opruimen

```bash
python scripts/deployment.py undo
```

Dit breekt de VM's en het netwerk af en kan niet ongedaan worden gemaakt. Haal eerst op wat je wilt houden.

## Bekende verbeterpunten

- **Een beleid van buiten de repo.** Het beleid moet nu als bestand in de repo staan, bijvoorbeeld `data/beleid.md`.
- **Losmaken van GRFICS.** De kern (regels schrijven, het programma dat controleert en de poort) werkt op elk
  Modbus/TCP-netwerk, maar het omzetten van een opname gaat nog uit van de apparaten van GRFICSv3. Voor een eigen netwerk
  is een profiel per netwerk nodig (de rol van elk adres) en een import voor een willekeurige opname. Een ander protocol,
  zoals S7 of DNP3, vraagt daarna een eigen vertaling van het verkeer en een eigen vorm van het beleid.
- **De goedgekeurde regels toepassen.** Het programma dat met de regels controleert (`bench/grfics.py`, `check`) is er,
  maar er is nog geen opdracht die de goedgekeurde regels loslaat op een nieuwe opname of op live verkeer.
- **Rommelige beleidsteksten** worden minder vaak goed omgezet. De poort vangt dat op, maar dan leest een mens meer na.
- **Niet als geheel getest:** `deployment.py data` en `bench vergelijken`. De stappen erin zijn met de hand gedaan;
  `bench regels` is van begin tot eind gedraaid, ook het automatisch goedkeuren met een vorige versie; het
  goedkeuren door een mens alleen in de tests.

## Als het misgaat

| Melding | Oorzaak en oplossing |
|---|---|
| `terraform init werkte niet` | De VPN staat uit, of de sleutels in `terraform.tfvars` kloppen niet |
| `ssh: connect to host ... Connection timed out` | De VPN staat uit, of je adres valt buiten het SSH-bereik dat je bij `deploy` opgaf |
| `Er is nog niets uitgerold` | Eerst `python scripts/deployment.py deploy` |
| `GRFICSv3 staat niet aan` | `deploy` opnieuw, en kies bij GRFICSv3 ja |
| `Niet in Ollama: ...` | Het model staat niet op de VM; voeg het toe bij `deploy` |

## Waar staat wat

| Map | Wat |
|---|---|
| `bench/` | De kern: verkeer omzetten, regels laten schrijven (`rules.py`), het programma dat controleert (`grfics.py`), nalezen (`review.py`) en de poort (`poort.py`) |
| `scripts/` | `deployment.py` en zijn opdrachten; `dekking.py` en `wijzigingen.py` om regels los na te lezen |
| `terraform/` | Het netwerk en de VM's op Educloud |
| `data/` | Het voorbeeldbeleid, en je eigen opnames, beleid en goedgekeurde regels |
| `onderzoek/` | Het onderzoek: de [volledige handleiding](onderzoek/HANDLEIDING.md) met alle opties en metingen, en [per hoofdstuk van het verslag](onderzoek/README.md) wat er draaide (profiel `onderzoek`) |
| `docs/`, `results/`, `tests/` | Het logboek, de uitkomsten van de metingen en de tests (profiel `onderzoek`) |
