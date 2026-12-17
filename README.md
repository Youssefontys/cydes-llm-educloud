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
| `beleid` | Je wilt je eigen beleid laten omzetten in regels en die gebruiken | `bench/`, `scripts/`, `terraform/` en een voorbeeldbeleid (`data/beleid.voorbeeld.md`). Het onderzoek, de metingen, de tests, de datasets van het onderzoek en het vergelijken van methodes verdwijnen |
| `onderzoek` | Je wilt het onderzoek nalopen of verder ontwikkelen | Alles |

In een git-kloon verdwijnen de bestanden met `git sparse-checkout`: git ziet dat niet als een wijziging, `git pull`
blijft werken, en met het profiel `onderzoek` staat alles er weer. Zonder git (een zip) worden ze echt verwijderd.

## Zo gebruik je de repo, stap voor stap

Het menu van `python scripts/deployment.py` toont wat nu kan. Zonder omgeving op Educloud is dat `omgeving` of `undo`;
staat de omgeving er, dan `beleid`, `tests` (alleen bij het profiel `onderzoek`) of `undo`. Typen kan altijd alles, ook
`omgeving` opnieuw (ander model). De oude namen `deploy`, `data` en `bench` werken nog.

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
   `~/.ssh/id_ed25519.pub` in Educloud bij *Compute* → *SSH key pairs* → *Create a SSH key pair*.

Invullen hoeft niet met de hand: `omgeving` vraagt de sleutels de eerste keer zelf, onzichtbaar, en zet ze in
`terraform/terraform.tfvars`. Daarna test het de verbinding met Educloud, haalt het je sleutelparen op, en kiest het
het paar dat bij `~/.ssh/id_ed25519` hoort; de naam hoef je dus niet te onthouden. Dat bestand is alleen leesbaar voor jou en komt nooit in git. Zonder terminal vul je het
zelf in (zie `terraform/terraform.tfvars.example`).

### 3. Kiezen en neerzetten

```bash
python scripts/deployment.py
```

Eerst kies je het profiel, daarna `omgeving`. De eerste keer vraagt het script je sleutels. Daarna vraagt het welke modellen (advies: `qwen3.5:4b-q4_K_M` en
`qwen3.5:9b-q4_K_M`), welke servergrootte (advies: Large Instance), of GRFICSv3 erbij moet (ja: daar komt je opname
vandaan) en wie bij SSH mag. Terraform laat zien wat het gaat doen en begint pas als je `yes` typt. Dat duurt ongeveer
10 minuten. Daarna kijkt het script zelf of alles draait: Ollama met de gekozen modellen, de benchmark op de VM, de
containers van GRFICS, en Suricata in de router.

Bij het profiel `beleid` maakt het script daarna meteen je eigen opname in GRFICS: eerst normaal verkeer, dan een
paar aanvallen. Die opname is de controle waarop de poort de regels test. Later nog een opname maken kan met
`python scripts/deployment.py opname`.

### 4. Je beleid

Kopieer `data/beleid.voorbeeld.md` naar `data/beleid.md` en schrijf daarin je beleid, in gewone taal: welke apparaten
met elkaar mogen praten, met welke function codes, binnen welke registers, en wie mag schrijven. Het beleid gaat over
het netwerk van GRFICSv3 (zie de bekende verbeterpunten).

### 5. Regels laten schrijven, nalezen en goedkeuren

```bash
python scripts/deployment.py beleid
```

Het script neemt `data/beleid.md` als het er is, je opname als controle, de modellen op de VM, en als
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

### 6. De goedgekeurde regels gebruiken

Na het goedkeuren vraagt `beleid` wat je met de regels doet (zijn er al goedgekeurde regels, dan kun je hier ook meteen
naartoe):

| Keuze | Wat er gebeurt |
|---|---|
| `live` (standaard) | Meekijken met al het verkeer van de PLC, ook binnen het ICS-netwerk, terwijl het binnenkomt. Een overtreding verschijnt meteen; dezelfde overtreding binnen 10 seconden telt het programma, en elke 30 seconden komt er een overzicht. Ctrl+C stopt |
| `opname` | Een opname controleren: een nieuwe (het script neemt dan normaal verkeer en een paar aanvallen op in GRFICS) of een bestaande. Een gewoon programma loopt elk verzoek langs met je regels, en zegt per overtreding wie, wat en welke regel, of elke aanval gevangen is, en of er alarm was op normaal verkeer |
| `router` | De regels in de IDS van de router van GRFICSv3 zetten (Suricata): die slaat dan alarm, en blokkeert niets. Daarna kun je ook laten blokkeren met iptables: op poort 502 laat de router dan alleen door wie in de regels staat. Het script laat eerst zien wat het wordt, en blokkeert pas na een extra ja |
| `uit` | De regels weer van de router halen, ook het blokkeren |

Zo ziet live meekijken eruit (getest op de VM, met een aanval vanaf de Kali en twee vanaf het werkstation):

```
👀 Live meekijken bij de PLC. Ctrl+C stopt.
🚨 09:37:03  Kali 192.168.90.6 → PLC 192.168.95.2, fc 3   onbekende client: Kali 192.168.90.6 mag PLC 192.168.95.2 niet benaderen
🚨 09:37:04  engineering workstation 192.168.95.5 → PLC 192.168.95.2, fc 43   verboden function code: function code 43 mag niet op PLC 192.168.95.2
🚨 09:37:04  engineering workstation 192.168.95.5 → PLC 192.168.95.2, fc 3   buiten de registers: holding registers 20-21 valt buiten 10-13
   … 3178 verzoeken, 3 overtredingen
```

Er zit geen AI in het meekijken: een gewoon programma controleert elk verzoek met de goedgekeurde regels. Daarom speelt
het contextvenster geen rol, en houdt het al het verkeer bij (zo'n 110 verzoeken per seconde bij de PLC van GRFICS).

Zo ziet de controle van een opname eruit:

```
🔎 51586 verzoeken gecontroleerd, 20 breken een regel.
   00:36:14  Kali 192.168.90.6 → PLC 192.168.95.2, fc 1 op 40   ❌ onbekende client: Kali 192.168.90.6 mag PLC 192.168.95.2 niet benaderen
   00:36:39  engineering workstation 192.168.95.5 → PLC 192.168.95.2, fc 3 op 9   ❌ buiten de registers: holding registers 9-9 valt buiten 10-13
   ...
✅ Aanvallen gevangen: 20 van 20
✅ Alarm op normaal verkeer: 0
```

Zonder `deployment.py`:

```bash
ssh -p 2222 ubuntu@<adres> "sudo nsenter -t \$(sudo docker inspect -f '{{.State.Pid}}' plc) -n tcpdump -i eth1 -nn -U -w - 'tcp port 502' 2>/dev/null" \
    | python -m bench.live --regels data/regels.goedgekeurd.json
python -m bench.controleer data/raw/<opname> --regels data/regels.goedgekeurd.json
python -m bench.router data/regels.goedgekeurd.json              # de Suricata-regels
python -m bench.router data/regels.goedgekeurd.json --iptables   # de iptables-opdrachten
```

Suricata zit in de router en ziet dus alleen verkeer tussen de DMZ en het ICS-netwerk, zoals de HMI en de Kali naar de
PLC. Het werkstation, de PLC en de veldapparaten praten binnen het ICS-netwerk buiten de router om; dat verkeer zien
live meekijken en de controle van een opname wel, want die kijken bij de PLC zelf.

### 7. Opruimen

```bash
python scripts/deployment.py undo
```

Elke stap vraagt eerst, met nee als standaard: het netwerk en de VM's op Educloud (Terraform vraagt daarna nog een keer
om `yes`), je sleutels in `terraform/terraform.tfvars`, en je keuzes. Afbreken kan niet ongedaan worden gemaakt. Wat je
maakte, blijft: je beleid, opnames en goedgekeurde regels in `data/`, en de uitkomsten in `results/`.

## Bekende verbeterpunten

- **Een beleid van buiten de repo.** Het beleid moet nu als bestand in de repo staan, bijvoorbeeld `data/beleid.md`.
- **Losmaken van GRFICS.** De kern (regels schrijven, het programma dat controleert en de poort) werkt op elk
  Modbus/TCP-netwerk, maar het omzetten van een opname gaat nog uit van de apparaten van GRFICSv3. Voor een eigen netwerk
  is een profiel per netwerk nodig (de rol van elk adres) en een import voor een willekeurige opname. Een ander protocol,
  zoals S7 of DNP3, vraagt daarna een eigen vertaling van het verkeer en een eigen vorm van het beleid.
- **Live meekijken slaat alleen alarm.** Het blokkeert niets en bewaart de alarmen niet; het is een venster in de
  terminal. Alarmen doorsturen (bijvoorbeeld naar Wazuh, dat GRFICSv3 met `--profile siem` meebrengt) of laten
  doordraaien als dienst, is een volgende stap.
- **Suricata en de rand van de registers.** Een verzoek dat binnen de registermap begint en eroverheen loopt, ziet de
  Suricata-regel niet, want daarvoor moet hij rekenen met het aantal registers. Op de opname van 7 december ving Suricata
  daardoor 17 van de 20 aanvallen, zonder vals alarm; de controle van een opname ving ze alle 20.
- **Blokkeren met iptables** kan het webscherm van de router overschrijven, en bij een herstart van de router is het weg.
- **Rommelige beleidsteksten** worden minder vaak goed omgezet. De poort vangt dat op, maar dan leest een mens meer na.
- **Niet als geheel getest:** `opname` en `tests`. De stappen erin zijn met de hand gedaan. Op de VM gedraaid: regels
  schrijven en automatisch goedkeuren met een vorige versie, live meekijken (drie aanvallen gemeld, geen vals alarm op
  bijna 5.000 normale verzoeken), de controle van een opname, Suricata in de router (met een
  echt alarm op de Kali) en blokkeren met iptables (de Kali kwam er niet meer door, de bestaande verbinding van de HMI liep door). Goedkeuren door een
  mens alleen in de tests.

## Als het misgaat

| Melding | Oorzaak en oplossing |
|---|---|
| `terraform init werkte niet` | De VPN staat uit, of de sleutels in `terraform.tfvars` kloppen niet |
| `ssh: connect to host ... Connection timed out` | De VPN staat uit, of je adres valt buiten het SSH-bereik dat je bij `omgeving` opgaf |
| `Er is nog niets uitgerold` | Eerst `python scripts/deployment.py omgeving` |
| `GRFICSv3 staat niet aan` | `omgeving` opnieuw, en kies bij GRFICSv3 ja |
| `FOUT bij: ...` tijdens `omgeving` | Een stap op een VM ging mis; de laatste regels van het log staan erbij. Het hele log: `/var/log/cydes-bootstrap.log` op de VM met Ollama, `~/cydes-grfics.log` (van root) op de GRFICS-VM |
| `Niet in Ollama: ...` | Het model staat niet op de VM; voeg het toe bij `omgeving` |
| `De regels in de router zetten werkte niet` | Draait GRFICS? `ssh -p 2222 ubuntu@<adres>`, dan `sudo docker ps` |

## Waar staat wat

| Map | Wat |
|---|---|
| `bench/` | De kern: verkeer omzetten, regels laten schrijven (`rules.py`), het programma dat controleert (`grfics.py`), nalezen (`review.py`), de poort (`poort.py`), live meekijken (`live.py`), een opname controleren (`controleer.py`) en de regels voor de router (`router.py`) |
| `scripts/` | `deployment.py` en zijn opdrachten; `dekking.py` en `wijzigingen.py` om regels los na te lezen |
| `terraform/` | Het netwerk en de VM's op Educloud |
| `data/` | Het voorbeeldbeleid, en je eigen opnames, beleid en goedgekeurde regels |
| `onderzoek/` | Het onderzoek: de [volledige handleiding](onderzoek/HANDLEIDING.md) met alle opties en metingen, en [per hoofdstuk van het verslag](onderzoek/README.md) wat er draaide (profiel `onderzoek`) |
| `docs/`, `results/`, `tests/` | Het logboek, de uitkomsten van de metingen en de tests (profiel `onderzoek`) |
