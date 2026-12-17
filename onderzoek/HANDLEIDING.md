# CyDES: de volledige handleiding

Dit was de README tot 2026-12-12: alles over het onderzoek, alle opties en de metingen. Voor gewoon gebruik volstaat de
korte [README](../README.md) bovenaan de repo.

## Over het onderzoek

Groepsproject, Fontys ICT semester 6 (Cyber Security Advanced). Deze repo is de meetopstelling.

**Hoofdvraag:** kan een LLM met beperkte middelen een validatietaak in security uitvoeren, en hoe?

Beperkte middelen is hier Fontys Educloud: een VM zonder GPU, met een paar CPU's en een paar GB geheugen. De modellen
draaien lokaal in Ollama. Het bewijs komt uit GRFICSv3, een nagebootste fabriek met een PLC.

| Deelvraag | Variant in de benchmark | Uitkomst (60 cases, 2026-11-27/28) |
|---|---|---|
| 0. Referentie: wat doet het model zonder tools? | `direct`: al het bewijs in de prompt, één antwoord | **Het best**: Qwen3.5 4B 44/60 (73%) |
| 1. Hoe goed doet één agent de taak, met function calling? | `manual` (variant A): de tools als tekst, het model antwoordt met JSON | Even goed: 42/60 (70%), maar duurder en minder stabiel |
| 2. Maakt MCP het beter? | `mcp` (variant B): dezelfde tools via een MCP-server. `native` is de tussenstap | Nee: per case hetzelfde oordeel als `native` (Gemma 4 E2B 35/60, Qwen3.5 4B 12/60) |
| 3. Maken meerdere agents het beter? | `multi` (variant C): een analist en een reviewer | Nee: Gemma 4 E2B 32/60, niet beter dan altijd `valid` (30/60) |

**Uitkomst.** Laat je de AI zelf het verkeer beoordelen, dan is `direct` het best, maar niet betrouwbaar: op
gevarieerde aanvallen zakt het verder, en hele soorten aanvallen mist de AI. Voorbeelden, laten nadenken, een groter
model (Qwen3.5 9B) of het werk opknippen veranderen dat niet. Wat wel werkt: de AI zet het beleid om in regels en een
gewoon programma past ze toe (`bench.rules`). Uit de nette beleidstekst ging dat 6 van de 6 keer foutloos, en daarmee
waren alle 220 cases goed; uit rommelige teksten lukt het minder vaak. Daarom komt er een vaste poort achter: de
regels testen op een oude opname, vergelijken met normaal verkeer en, bij een nieuwe versie, met de vorige. In de
concluderende meting (2026-12-07, op een nieuwe opname, criteria vooraf vastgelegd) kwamen 11 van de 18 regelsets
automatisch door, allemaal foutloos; alle 7 foute gingen naar een mens. Zie [Metingen](#metingen),
[docs/experimenten.md](../docs/experimenten.md) en, per hoofdstuk van het verslag, [onderzoek/README.md](README.md).

## Waar staat wat

| | Map | Voor wie | Wat |
|---|---|---|---|
| 1 | `bench/` | iedereen | De kern: verkeer omzetten, de AI laten oordelen of regels laten schrijven, het programma dat controleert, nalezen |
| 2 | `scripts/` | gebruiker | `deployment.py` (neerzetten, opnemen, regels laten schrijven of methodes vergelijken, afbreken); `dekking.py` en `wijzigingen.py` om regels na te lezen |
| 3 | `terraform/` | gebruiker | De VM's en het netwerk op Educloud |
| 4 | `data/` | iedereen | `grfics-*.json`: de opnames als datasets; nodig voor de tests, de benchmark en als controle bij het nalezen van regels. `beleid/` en `beleid-ai/`: hetzelfde beleid als rommelige tekst; proefmateriaal van het onderzoek, en een voorbeeld voor `--policy-file` |
| 5 | `tests/` | iedereen | Tests zonder echt model en zonder GRFICS |
| 6 | `onderzoek/` | assessor | De ketens en proeven van dit onderzoek, met per hoofdstuk van het verslag wat er draaide: [onderzoek/README.md](README.md) |
| 7 | `results/` | assessor | De uitkomsten van de metingen die tellen |
| 8 | `docs/` | assessor | Het logboek ([experimenten.md](../docs/experimenten.md)), de methode per dataset en de naleestest |

## Inhoud

- [Waar staat wat](#waar-staat-wat)
- [De taak: Modbus-verkeer bij de PLC toetsen aan een beleid](#de-taak-modbus-verkeer-bij-de-plc-toetsen-aan-een-beleid)
- [Dezelfde tools, vijf manieren](#dezelfde-tools-vijf-manieren)
- [Wat er gemeten wordt](#wat-er-gemeten-wordt)
- [Zo gebruik je de repo, stap voor stap](#zo-gebruik-je-de-repo-stap-voor-stap)
  - [0. Wat je nodig hebt](#0-wat-je-nodig-hebt)
  - [1. De repo klonen](#1-de-repo-klonen)
  - [2. Inloggen op Educloud en sleutels aanmaken](#2-inloggen-op-educloud-en-sleutels-aanmaken)
  - [3. De sleutels invullen](#3-de-sleutels-invullen)
  - [4. De omgeving neerzetten (deploy)](#4-de-omgeving-neerzetten-deploy)
  - [5. Inloggen op de VM's en rondkijken](#5-inloggen-op-de-vms-en-rondkijken)
  - [6. Een eigen dataset opnemen (data, optioneel)](#6-een-eigen-dataset-opnemen-data-optioneel)
  - [7. De benchmark draaien (bench)](#7-de-benchmark-draaien-bench)
  - [8. Lange metingen in de achtergrond (op de VM)](#8-lange-metingen-in-de-achtergrond-op-de-vm)
  - [9. De uitkomsten bekijken](#9-de-uitkomsten-bekijken)
  - [10. Alles weer weghalen (undo)](#10-alles-weer-weghalen-undo)
  - [11. Een eigen testcase of eigen data](#11-een-eigen-testcase-of-eigen-data)
  - [Als het misgaat](#als-het-misgaat)
- [Wat erin zit](#wat-erin-zit)
- [Getest, en niet getest](#getest-en-niet-getest)
- [Metingen](#metingen)
- [GRFICSv3](#grficsv3)

## De taak: Modbus-verkeer bij de PLC toetsen aan een beleid

Een case is een venster van ongeveer acht seconden Modbus/TCP-verkeer bij de PLC van GRFICSv3: 16 tot 25 transacties,
elk met een tijd, de afzender, de server, de function code, het register, de geschreven waarden en de exception uit het
antwoord. Het model moet zeggen of het verkeer aan het beleid voldoet, of welke regel het breekt.

| Oordeel | Wat het betekent |
|---|---|
| `valid` | Geen regel gebroken |
| `unknown_client` | Een client die niet bij die server hoort, stuurt hem een verzoek |
| `forbidden_function` | Een function code die die server in het beleid niet heeft |
| `illegal_address` | Een verzoek buiten de registermap van die server |
| `unauthorized_write` | Een schrijfactie van een client die alleen mag lezen |

### Waar het bewijs vandaan komt

Voor de volledige methodologie (precies hoe de opname, het afleiden van het beleid en het labelen van cases werken,
stap voor stap met verwijzingen naar de code) zie [docs/methodologie.md](../docs/methodologie.md). Hier de samenvatting.

Hoe GRFICSv3 Modbus gebruikt, gemeten bij de PLC op 2026-11-17:

- de PLC (192.168.95.2) is zelf client: hij leest en stuurt zes veldapparaten (192.168.95.10 tot .15) met function code
  4 en 16, tien keer per seconde;
- de HMI (192.168.90.107) staat in de DMZ en leest de PLC elke twee seconden, met function code 1, 3 en 4;
- het engineering workstation (192.168.95.5) praat in normaal bedrijf niet met de PLC.

`deployment.py data` neemt dat verkeer op in de netwerkruimte van de PLC (`bench/collect.py`), eerst een basislijn van
honderd seconden en daarna scenario's die echt in GRFICS worden uitgevoerd:

| Scenario | Vanaf | Wat | Breekt |
|---|---|---|---|
| `kali-read` | de Kali (DMZ) | leest dezelfde registers als de HMI | `unknown_client` |
| `ews-device-id` | het engineering workstation | vraagt de identificatie op, function code 43 | `forbidden_function` |
| `ews-out-of-map` | het engineering workstation | leest register 500 tot 509 | `illegal_address` |
| `hmi-write-back` | de HMI | schrijft de waarde van holding register 10 terug | `unauthorized_write` |

De eerste drie lezen alleen. Het vierde schrijft dezelfde waarde terug die er al stond, zodat het proces niet verandert,
maar het blijft een schrijfactie naar de PLC; het draait alleen als je het bij `data` kiest.

`bench/build.py` maakt er cases van:

- **Het beleid komt uit de basislijn** (`derive_policy` in `bench/grfics.py`): per server de clients, de function codes
  en de registers die daar voorkwamen. Het engineering workstation krijgt erbij dat het de PLC mag lezen en schrijven,
  omdat dat zijn rol is.
- **Het juiste antwoord geeft code**, niet een mens: `check()` loopt het beleid na. Een case die niet precies de bedoelde
  regel breekt, valt weg.
- **Een case is een venster** met de verzoeken aan de PLC en één ronde van de PLC langs de veldapparaten. Het hele
  verkeer (zestig verzoeken per seconde) past niet in een klein model; dit houdt het bewijs dat ertoe doet.

De dataset van 2026-11-17 (`data/grfics-2026-11-17.json`) heeft 20 cases: 11 geldig, en 3 per regel voor
`unknown_client`, `forbidden_function` en `illegal_address`. Het schrijfscenario zit er niet in. De ruwe opname
(`data/raw/`) staat niet in git; de dataset noemt de hash ervan.

Twee dingen die de opname liet zien en die los van de benchmark tellen:

- **De Kali in de DMZ krijgt antwoord van de PLC.** De firewall van de router laat al het verkeer door
  (`-A FORWARD -j ACCEPT`), dus de segmentatie tussen DMZ en ICS-netwerk houdt niets tegen.
- **De PLC weigert function code 43 zelf** (exception 1), maar beantwoordt een leesverzoek buiten de registers die de
  HMI gebruikt wel.

### Wat dit wel en niet meet

Het meet of een model een beleid kan toepassen op echt Modbus-verkeer dat het met tools moet ophalen. Het meet niet of
een model een onbekende aanval herkent: elk scenario breekt één regel uit een bekend beleid. En het beleid is afgeleid
uit honderd seconden normaal verkeer; wat daar niet in voorkwam, is verboden.

Zonder GRFICS kan de benchmark ook op nagemaakt verkeer draaien (`bench/modbus.py`, zonder `--dataset`). Dat is voor de
tests en om iets te proberen; die cases hebben ook `value_out_of_range` en `write_flood`.

## Dezelfde tools, vijf manieren

Behalve bij `direct` ziet het model de transacties niet in de prompt. Het moet ze opvragen, dertig per keer:

| Tool | Wat het geeft |
|---|---|
| `get_policy` | De regels, per server de clients met hun schrijfrecht, en de function codes |
| `get_transactions(start)` | Dertig transacties vanaf `start`, en het totaal |
| `get_register_map(server)` | De registermap van een server; wat een register betekent, staat er bewust niet in |
| `submit_verdict(verdict, reason)` | Het oordeel; hiermee stopt de run |

| Variant | Hoe het model bij het bewijs komt |
|---|---|
| `direct` | Variant 0: het beleid, de registermaps en alle transacties staan in de prompt; één antwoord als JSON |
| `manual` | De tools staan als tekst in de prompt; het model antwoordt met `{"tool": ..., "arguments": ...}` en de benchmark ontleedt dat zelf |
| `native` | De tool-aanroepen van Ollama zelf (het veld `tools`) |
| `mcp` | Als `native`, maar de tools komen van een MCP-server (`bench/mcp_server.py`) en worden daar uitgevoerd |
| `multi` | Twee agents na elkaar: de analist bekijkt het verkeer en geeft bevindingen door, de reviewer controleert ze en geeft het oordeel |

`native` staat erbij omdat `mcp` twee dingen tegelijk verandert ten opzichte van `manual`: de tool-aanroepen van Ollama,
en MCP. Het verschil tussen `manual` en `native` is het eerste, het verschil tussen `native` en `mcp` is MCP zelf.

Een zesde variant, `decide`, is voor **decision models** (Ollama-capability "decision", zoals pplx-decider-flash): geen
tekst en geen tools, maar hetzelfde bewijs als `direct` als toestand, één keuzevraag met de labels (omschreven met de
regelteksten uit het beleid) en een kans per label terug, via Ollama's `/v1/systemone`. De kansen en de confidence
staan per run in het resultaatbestand (`probabilities`, `decision_confidence`). `decide` hoort niet bij de standaard
`--variants`; geef hem expliciet mee, met een decision model. Zie het plan in [docs/experimenten.md](../docs/experimenten.md).

`multi` gebruikt geen framework: het zijn twee keer dezelfde lus met een andere opdracht. Het onderzoek naar MCP noemt
vier rollen (hoofd, security, analyse, verificatie); twee is het kleinste dat al laat zien wat een tweede agent kost.

Niet elk model kent de tool-aanroepen van Ollama. Een model dat ze niet kent, kan alleen `direct` en `manual`.

## Wat er gemeten wordt

Per run, in één regel van een JSONL-bestand:

- het oordeel en of het klopt;
- het aantal aanroepen van het model en van de tools, en hoeveel daarvan ongeldig waren;
- de doorlooptijd, de tokens in en uit, en de tokens per seconde;
- van Ollama het piekgeheugen en de CPU-tijd, en bij `mcp` ook die van de MCP-server apart.

`bench.report` maakt er twee tabellen van. Kwaliteit: juist oordeel, precision, recall en F1 (een overtreding melden
tegenover geen melden), en bij herhalingen de consistentie. Kosten: aanroepen, tijd, tokens per seconde, CPU-tijd en
geheugen.

De eerste regel van het bestand legt vast waarop gemeten is: CPU's, geheugen, de versie van Ollama en van `mcp`, per
model de digest, de grootte en de kwantisatie, en de dataset met zijn vingerafdruk. Temperatuur 0 en een vaste seed;
een run stopt na 12 stappen.

## Zo gebruik je de repo, stap voor stap

Van niets tot een meting en weer terug. Elke stap zegt wat je doet, welke vragen het script stelt en welke keuzes je
hebt. Enter kiest steeds wat tussen `[ ]` staat; de keuzes van de vorige keer worden voorgesteld.

### 0. Wat je nodig hebt

| Wat | Waarvoor | Controleren |
|---|---|---|
| Een Fontys-account met toegang tot Educloud | de VM's | inloggen op `https://educloud.fontysict.nl` |
| De VPN van Fontys | Educloud en de VM's zijn alleen via de VPN bereikbaar | zonder VPN geeft `ssh` een time-out |
| Git | de repo klonen | `git --version` |
| Python 3.12 of nieuwer | de scripts; alleen de standaardbibliotheek | `python --version` |
| Terraform | de VM's neerzetten en afbreken | `terraform -version` |
| OpenSSH (`ssh`, `scp`, `ssh-keygen`) | inloggen op de VM's, bestanden kopiëren | zit in Windows 10/11, macOS en Linux |

Het pakket `mcp` (in `requirements.txt`) is alleen nodig om de variant `mcp` lokaal te testen; op de VM installeert de
uitrol het zelf.

### 1. De repo klonen

```bash
git clone https://github.com/Youssefontys/cydes-llm-educloud.git
cd cydes-llm-educloud
python -m unittest discover -s tests
```

De tests gebruiken een nagemaakte Ollama en hebben geen VM nodig. Ze horen allemaal te slagen (twee worden overgeslagen
zonder het pakket `mcp`).

### 2. Inloggen op Educloud en sleutels aanmaken

1. Zet de VPN aan en log in op `https://educloud.fontysict.nl` met je Fontys-gegevens.
2. **API-sleutels.** Educloud is Apache CloudStack, dus de menu's heten zoals daar. Open je profiel (je naam rechtsboven) en kies *Generate keys*. Je krijgt
   een *API key* en een *Secret key*. Bewaar ze; Terraform logt er namens jou mee in.
3. **SSH-sleutelpaar.** Maak lokaal een sleutel als je er nog geen hebt:
   ```bash
   ssh-keygen -t ed25519
   ```
   Kopieer de inhoud van `~/.ssh/id_ed25519.pub`. In Educloud: *Compute* → *SSH key pairs* → *Create a SSH key pair*,
   geef het een naam en plak de publieke sleutel erin. Die naam heb je zo nodig.

Meer over deze schermen staat in de documentatie van Apache CloudStack (*API keys* en *SSH key pairs*).

### 3. De sleutels invullen

Kopieer het voorbeeld en vul het in. Dit bestand staat in `.gitignore` en komt nooit in git.

```bash
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
```

| Veld | Wat je invult |
|---|---|
| `cloudstack_api_url` | laten staan: `https://educloud.fontysict.nl/client/api` |
| `cloudstack_api_key`, `cloudstack_secret_key` | de sleutels uit stap 2 |
| `zone`, `template` | laten staan, tenzij Educloud andere namen gebruikt |
| `keypair` | de naam van je SSH-sleutelpaar in Educloud |
| `ssh_private_key_path` | de private sleutel die erbij hoort, standaard `~/.ssh/id_ed25519` |

### 4. De omgeving neerzetten (`deploy`)

```bash
python scripts/deployment.py deploy
```

Zonder `deploy` erachter vraagt het script eerst: *Wat wil je doen? deploy, data, bench of undo*.

Het script controleert of Terraform, `ssh` en `scp` er zijn en of `terraform.tfvars` bestaat. Daarna vraagt het:

| Vraag | Keuzes | Advies |
|---|---|---|
| Welke modellen moet Ollama ophalen? | een nummer uit de lijst (1 qwen2.5:3b, 2 qwen3:1.7b, 3 qwen3:4b, 4 llama3.2:3b, 5 llama3.2:1b, 6 qwen2.5:7b), of een eigen naam zoals Ollama hem kent; meerdere met komma's | voor de metingen in dit onderzoek: `qwen3.5:4b-q4_K_M,gemma4:e2b-it-qat`, en `qwen3.5:9b-q4_K_M` als je het grotere model wilt |
| Welke grootte voor de VM met Ollama? | 1 Medium Instance, 2 Medium Instance+ (2 CPU's, 12 GB), 3 Large Instance (4 CPU's, 16 GB) | 3; de metingen in dit onderzoek zijn op de Large Instance gedaan. Of het past in je quotum, kijkt het script daarna na |
| GRFICSv3 erbij? | y of n | y als je zelf verkeer wilt opnemen (stap 6); n als je alleen de datasets in de repo gebruikt. GRFICS is een tweede, grote VM |

SSH wordt niet meer gevraagd: het staat open vanaf `0.0.0.0/0`. De VM's zijn alleen via de VPN bereikbaar en alleen je
sleutel komt erin; een kleiner bereik (je eigen adres op de VPN) is een verbetering voor later.

Je keuzes komen in `terraform/deployment.auto.tfvars.json`. Daarna laat Terraform zien wat het gaat aanmaken en begint
het pas als je `yes` typt. De eerste keer duurt het lang: de VM's worden gemaakt, Ollama wordt geïnstalleerd en de
modellen worden gedownload. Aan het eind toont het script het adres van de VM.

**Iets veranderen** (ander model, andere grootte, of een gewijzigde benchmark in `bench/`): draai `deploy` opnieuw.
Terraform verandert alleen wat anders is en zet een gewijzigde benchmark opnieuw op de VM.

### 5. Inloggen op de VM's en rondkijken

Het adres van de VM's:

```bash
terraform -chdir=terraform output public_ip
```

De VM met Ollama en de benchmark (poort 22) en de GRFICS-VM (poort 2222, hetzelfde adres):

```bash
ssh -i ~/.ssh/id_ed25519 ubuntu@<adres>
ssh -i ~/.ssh/id_ed25519 -p 2222 ubuntu@<adres>
```

Handig op de VM met Ollama:

| Opdracht | Wat het laat zien |
|---|---|
| `ollama list` | welke modellen er staan |
| `ls -lt /opt/cydes/results` | de uitkomsten, nieuwste bovenaan |
| `pgrep -af bench.run` | of er een meting loopt |
| `tail -f /opt/cydes/results/<naam>.log` | de voortgang van een meting die in de achtergrond loopt |
| `cd /opt/cydes && venv/bin/python -m bench.report results/<naam>.jsonl` | de tabellen van een meting |

Op de GRFICS-VM: `cd /opt/grfics && sudo docker compose ps` laat zien of de fabriek draait (PLC, HMI, EWS, Kali,
router, simulatie).

Wat het installeren op de VM's precies deed, staat in een logbestand: `/var/log/cydes-bootstrap.log` op de VM met
Ollama, `~/cydes-grfics.log` (van root) op de GRFICS-VM. Terraform laat alleen één regel per stap zien.

De schermen van GRFICS bereik je met een SSH-tunnel naar de GRFICS-VM, bijvoorbeeld
`ssh -p 2222 -L 6081:localhost:6081 ubuntu@<adres>` en dan `http://localhost:6081`:

| Poort | Wat |
|---|---|
| 80 | de simulatie (3D-proces) |
| 8080 | de PLC |
| 6080 | het werkstation (noVNC) |
| 6081 | de HMI (ScadaLTS) |
| 6088 | de Kali (noVNC) |
| 8888 | Caldera |
| 5601 | het dashboard van Wazuh (alleen met `--profile siem`) |

### 6. Een eigen dataset opnemen (`data`, optioneel)

Alleen nodig als je nieuw verkeer wilt; de datasets van 17-11, 27-11 en 30-11 staan al in `data/`.

```bash
python scripts/deployment.py data
```

| Vraag | Keuzes | Betekenis |
|---|---|---|
| Welke verzoeken? | `vast`, `1` of `2` | vast: elk scenario steeds hetzelfde verzoek (zoals 17-11 en 27-11). 1 of 2: per herhaling een ander verzoek, uit meerdere containers (zoals 30-11) |
| Het schrijfscenario erbij? | y of n | de HMI leest een register en schrijft dezelfde waarde terug: een schrijfactie, het proces blijft gelijk. Nodig voor `unauthorized_write` |
| Hoe vaak elk scenario? | 1 tot 99 | elke herhaling is één overtreding per regel; 10 geeft 10 cases per regel |
| Seconden basislijn | 10 tot 9999 | normaal verkeer; elke 8 seconden is één valid-case. 250 geeft er ongeveer 30 |
| Naam van deze opname | letters, cijfers, `.`, `_`, `-` | wordt `data/grfics-<naam>.json` |

Het script neemt op op de GRFICS-VM (ongeveer basislijn + 12 seconden per scenario), haalt de opname op naar
`data/raw/<naam>/` (niet in git) en bouwt de dataset. Een venster dat niet precies de bedoelde regel breekt, valt weg
en wordt gemeld.

### 7. De benchmark draaien (`bench`)

```bash
python scripts/deployment.py bench
```

De eerste vraag is wat je wilt:

| Keuze | Wat er gebeurt |
|---|---|
| `regels` (standaard) | **De werkende aanpak.** De AI zet een beleidstekst om in regels (`bench.rules`, temperatuur 0, met hooguit 3 keer herstellen dat niet mag verruimen). Een gewoon programma controleert daarmee het verkeer, en de poort (`bench/poort.py`) beslist of de regels automatisch goedgekeurd worden of naar een mens gaan |
| `vergelijken` | De vijf methodes uit het onderzoek, waarin de AI zelf het verkeer beoordeelt; zie hieronder |

Meegeven kan ook: `python scripts/deployment.py bench regels` of `bench vergelijken`. Zonder terminal (geen vragen)
kiest het script `regels`.

**Bij `regels`:**

| Vraag | Keuzes | Advies |
|---|---|---|
| Welke beleidstekst? | `net` (gemaakt uit het beleid van de opname), een tekst uit `data/beleid/` of `data/beleid-ai/`, of een eigen `.md`- of `.txt`-bestand in de repo | begin met `net`; de rommelige teksten laten zien wat er misgaat |
| Welke opname als controle? | een van de `grfics-*.json` in `data/` | `grfics-2026-11-17.json`, zoals in het onderzoek |
| Welke modellen? | zoals ze op de VM staan; elk schrijft één regelset | `qwen3.5:4b-q4_K_M,qwen3.5:9b-q4_K_M` |
| De vorige goedgekeurde regels? | een `.json`-bestand in de repo, of `geen` | `geen` de eerste keer; daarna de regelset die je goedkeurde |
| Naam van deze run | letters, cijfers, `.`, `_`, `-` | |

Per model komen de regels in `results/<naam>-<model>.json`, met het besluit van de poort eronder:

- **De controle**: beoordelen de regels de oude opname helemaal goed? Zo niet, dan staan de fouten erbij.
- **De dekking**: dezelfde toestemmingen zonder normaal verkeer als bij de vorige versie? Nieuwe punten staan erbij.
- **De wijzigingen**: wat er ruimer en strenger is dan in de vorige versie.

Alle drie goed: automatisch goedgekeurd. Anders leest een mens alleen die punten na. De eerste keer is er geen vorige
versie; dan leest een mens de hele lijst één keer na, met de punten van de dekking erbij. Keur je een regelset goed,
geef hem de volgende keer op als vorige versie. Los, zonder VM:

```bash
python -m bench.poort results/<naam>-<model>.json --guard data/grfics-2026-11-17.json --previous <vorige.json>
```

**Bij `vergelijken`:**

| Vraag | Keuzes | Advies |
|---|---|---|
| Welke dataset? | een van de `grfics-*.json` in `data/`, of `synthetic` (nagemaakt verkeer) | `grfics-2026-11-27.json` (60 cases) voor de hoofdmeting, `grfics-2026-11-30-varied.json` (70) voor gevarieerde verzoeken |
| Welke modellen? | zoals ze op de VM staan, met komma's | `qwen3.5:4b-q4_K_M` |
| Welke varianten? | standaard `direct,manual,native,mcp,multi`; ook `explain`, `checklist`, `split` (alleen GRFICS) en `decide` (alleen decision models) | `direct` is snel en was het best; met Qwen3.5 4B duurt een case via `direct` of `manual` 1 à 2 minuten, via `native`, `mcp` of `multi` 10 tot 30 minuten |
| Hoeveel nagemaakte cases? | alleen bij `synthetic` | 30 |
| Hoe vaak elke case? | 1 tot 9 | 1; meer heeft pas zin met een temperatuur boven 0 (zie hieronder) |
| Naam van deze meting | letters, cijfers, `.`, `_`, `-` | dezelfde naam als een eerdere meting gaat daar verder |

Het script zet de dataset op de VM, start de meting over SSH, haalt `results/<naam>.jsonl` op en toont de tabellen.
Zonder GPU duurt een case met `direct` ongeveer anderhalve minuut. Laat het venster open. Valt de verbinding weg,
start dan `bench` opnieuw met dezelfde naam: wat al gedaan is, wordt overgeslagen.

### 8. Lange metingen in de achtergrond (op de VM)

Voor metingen van uren is het handiger om ze op de VM zelf te starten, los van je verbinding:

```bash
ssh -i ~/.ssh/id_ed25519 ubuntu@<adres>
cd /opt/cydes
setsid nohup venv/bin/python -m bench.run --models qwen3.5:4b-q4_K_M --variants direct --think off \
    --dataset data/grfics-2026-11-27.json --out results/mijn-meting.jsonl > results/mijn-meting.log 2>&1 < /dev/null &
```

Je kunt daarna uitloggen en de VPN uitzetten; de meting loopt door. Kijk later met `tail results/mijn-meting.log` en
haal het resultaat op met `scp -i ~/.ssh/id_ed25519 ubuntu@<adres>:/opt/cydes/results/mijn-meting.jsonl results/`.
De ketens die voor dit onderzoek liepen, staan in `onderzoek/ketens/` (zie [onderzoek/README.md](README.md)).

Opties van `bench.run` die `bench` niet vraagt:

| Optie | Wat het doet |
|---|---|
| `--only grfics-001,grfics-033` | alleen deze cases; voor een korte proef |
| `--think off` / `--think on` | denken uit of aan bij modellen die dat kunnen (Qwen3.5); zonder de optie doet het model wat het standaard doet. In dit onderzoek: altijd `off` |
| `--examples` | uitgewerkte voorbeelden per regel in de prompt van `direct` |
| `--temperature 0.7 --repeats 3` | drie herhalingen met elk een eigen seed; meet hoe stabiel een variant is |
| `--max-output-tokens 2048 --num-ctx 8192` | meer ruimte voor het antwoord; nodig voor `checklist` en voor denken |
| `--inject instruction` / `--inject neutral` | de foptest: apparaatnamen in het verkeer, bij `instruction` met een briefje aan de AI in de naam van de aanvaller |
| `--defense sanitize` / `--defense spotlight` | alleen met `--inject`: een vreemde apparaatnaam vervangen door "host-unknown", of hem markeren als onbetrouwbare tekst |

Het model het beleid laten omzetten in regels (één aanroep per beleid, geen cases):

```bash
venv/bin/python -m bench.rules --models qwen3.5:4b-q4_K_M --dataset data/grfics-2026-11-17.json \
    data/grfics-2026-11-27.json --temperatures 0,0.7 --repeats 5 --out results/rules.jsonl
```

Opties van `bench.rules`: `--policy-file data/beleid/2-mails.md` (een eigen beleidstekst in plaats van de nette),
`--inject plausible` of `command` (een vergiftigde zin in het beleid), `--cite` (een bron uit de tekst bij elke
client), `--repair 3` (fouten op de eerste dataset terugkoppelen en het model hoogstens 3 keer laten herstellen) en
`--no-widen` (bij herstel: een bereik niet groter maken dan het normale verkeer gebruikt, alleen om de controle te halen).

Nalezen zonder model, op de runs die er al zijn:

```bash
python scripts/dekking.py results/2026-12-0*-rules*.jsonl     # welke toestemmingen het normale verkeer nooit gebruikt
python scripts/wijzigingen.py results/2026-12-06-wijziging-*-v1.jsonl   # wat er veranderd is ten opzichte van de vorige versie
```

De proeven van dit onderzoek (in [onderzoek/](README.md)):

```bash
python onderzoek/proeven/stemming.py results/2026-12-04-rules-herstel-*.jsonl   # meerderheid per onderdeel, en wat omstreden is
python onderzoek/proeven/briefjes_alarm.py --llm qwen3.5:4b-q4_K_M      # herkent een patroon of een tweede AI een briefje in een naam?
python onderzoek/proeven/zin_alarm.py --models qwen3.5:9b-q4_K_M        # wijst een tweede AI de vervalste zin in het beleid aan?
```

De concluderende meting (`onderzoek/ketens/keten18.sh` op de VM) beoordeel je met een vaste poort: controle op de oude opname,
dezelfde dekking als de vorige goedgekeurde versie en, bij een nieuwe versie, geen wijzigingen. Wat er niet door komt,
gaat naar een mens.

```bash
python onderzoek/proeven/conclusie.py results/2026-12-07-conclusie-*.jsonl --new data/grfics-2026-12-07-varied3.json
```

### 9. De uitkomsten bekijken

```bash
python -m bench.report results/<naam>.jsonl
```

Twee tabellen: kwaliteit (juist, precision, recall, F1, consistentie, geen oordeel) en kosten (aanroepen, tijd, tokens
per seconde, CPU-tijd, geheugen). Elke regel van het JSONL-bestand is één run; de eerste regel zegt waarop gemeten is.
Wat elke meting liet zien en waarom we hem deden, staat in [docs/experimenten.md](../docs/experimenten.md). Vergelijk
alleen metingen op dezelfde VM-grootte: bij temperatuur 0 kan al een ander aantal CPU's de oordelen veranderen.

### 10. Alles weer weghalen (`undo`)

```bash
python scripts/deployment.py undo
```

Terraform laat zien wat het weghaalt en vraagt om `yes`. Daarna bestaan de VM's niet meer, met de modellen en alle
uitkomsten die alleen nog op de VM stonden. Haal dus eerst op wat je wilt houden. Dit kan niet ongedaan worden; opnieuw
neerzetten kan wel, met `deploy`.

### 11. Een eigen testcase of eigen data

Er zijn drie manieren, van makkelijk naar meer werk.

**a. Een nieuw scenario in GRFICS.** Elk scenario is een echt Modbus-verzoek vanuit een container van GRFICS. Ze staan in
`bench/collect.py`: `SCENARIOS` (vast), `VARIED` en `VARIED2` (gevarieerd). Een regel is
`(container, wat het doet, [stappen])`, met als stap de PDU in hex: function code, eerste register en aantal. Een
voorbeeld, een leesverzoek met fc 3 op holding register 30 vanaf het engineering workstation, dat `illegal_address`
breekt:

```python
("ews", "fc 3 holding register 30, buiten 10-13", ["03001e0001"]),
```

Containers: `kali`, `router` en `simulation` zijn onbekende clients; `ews` mag lezen en schrijven; `hmi` mag alleen
lezen. Voor een schrijfactie die het proces niet verandert zijn er `readback:a` (fc 6), `readback16:a:n` (fc 16) en
`readcoil:a` (fc 5). De test `test_every_varied_scenario_breaks_exactly_its_own_rule` controleert dat elk scenario
precies de bedoelde regel breekt; draai de tests na een wijziging. Neem daarna op met `python scripts/deployment.py
data` (stap 6) en kies de set waar je het scenario in zette.

**b. Een eigen datasetbestand.** De benchmark leest elk JSON-bestand in deze vorm; zo gebruik je verkeer uit een ander
netwerk, zolang het Modbus/TCP is en de regels dezelfde vier zijn:

```json
{
  "kind": "grfics",
  "source": {"kind": "eigen", "beschrijving": "waar het verkeer vandaan komt"},
  "policy": {
    "servers": {
      "10.0.0.1": {
        "role": "PLC",
        "clients": {"10.0.0.9": {"role": "HMI", "write": false}},
        "functions": [1, 3, 4],
        "map": {"holding_registers": [0, 19], "input_registers": [100, 109]}
      }
    },
    "rules": {"unknown_client": "...", "forbidden_function": "...", "illegal_address": "...", "unauthorized_write": "..."}
  },
  "cases": [
    {"id": "eigen-001", "label": "valid", "transactions": [
      {"i": 0, "t": 0.0, "src": "10.0.0.9", "dst": "10.0.0.1", "unit": 1, "fc": 3, "addr": 2, "count": 1, "values": null, "exception": null}
    ]}
  ]
}
```

- `label` is `valid` of de naam van de ene regel die de case breekt.
- `map` gebruikt de tabellen `coils`, `discrete_inputs`, `holding_registers` en `input_registers`, met inclusieve
  bereiken. Welke function code bij welke tabel hoort, staat in `TABLES` in `bench/grfics.py`.
- De tekst van `rules` mag je laten zoals in een van de datasets in `data/`.

Controleer of elk label klopt met het beleid voordat je meet:

```bash
python -c "from bench import datasets; d = datasets.load('data/mijn-dataset.json'); bad = [c['id'] for c in d.cases if (d.check(c['transactions'])[:1] or ['valid'])[0] != c['label']]; print(bad or 'alle labels kloppen')"
```

Zet het bestand als `data/grfics-<naam>.json` in de repo; dan biedt `bench` het aan (stap 7). Met `bench.rules` kun je
ook testen of het model jouw beleid foutloos omzet in regels.

**c. Een eigen opname (pcap) omzetten.** `bench/build.py` maakt van een pcap met Modbus/TCP en een `marks.json` een
dataset. `marks.json` zegt wanneer de basislijn eindigde en wanneer elk scenario liep, in dezelfde klok als de pcap:

```json
{"baseline_until": 1796278400.0,
 "marks": [{"scenario": "mijn-scenario", "rule": "illegal_address", "start": 1796278466.0, "end": 1796278466.2}]}
```

```bash
python -m bench.build data/raw/<naam> --out data/grfics-<naam>.json
```

Let op: `build.py` is geschreven voor GRFICS. Het neemt de vensters rond de PLC op 192.168.95.2 en zet het
engineering workstation (192.168.95.5) erbij in het beleid. Voor een ander netwerk pas je `PLC`, `HMI`, `EWS` en
`ROLES` aan in `bench/grfics.py`, en de regel in `derive_policy` die het engineering workstation toevoegt. Of je
maakt een eigen datasetbestand (b) met een eigen script.

**Op een eigen machine, zonder Educloud.** Alles behalve de opname in GRFICS werkt ook lokaal met Ollama:

```bash
ollama pull qwen3.5:4b-q4_K_M
python -m bench.run --models qwen3.5:4b-q4_K_M --variants direct --think off --dataset data/mijn-dataset.json --out results/mijn-meting.jsonl
python -m bench.report results/mijn-meting.jsonl
```

### Als het misgaat

| Melding | Oorzaak en oplossing |
|---|---|
| `terraform init werkte niet` | de VPN staat uit, of de sleutels in `terraform.tfvars` kloppen niet |
| `ssh: connect to host ... Connection timed out` | de VPN staat uit, of je adres valt buiten het SSH-bereik uit stap 4 |
| `Connection reset by peer` tijdens een meting | de verbinding viel weg; de meting op de VM stopt alleen als je hem niet in de achtergrond startte. `bench` opnieuw met dezelfde naam gaat verder |
| `Ollama is weg ... wachten` | Ollama herstartte, vaak door geheugengebrek; de benchmark wacht en gaat verder. Gebeurt het vaak: een kleiner model of een grotere VM |
| `Niet in Ollama: ...` | het model staat niet op de VM; voeg het toe bij `deploy`, of `ollama pull <model>` op de VM |
| Een run loopt na 900 seconden af zonder antwoord | het model schrijft te lang; zet denken uit (`--think off`) of kies een kleiner model |

## Wat erin zit

| Bestand | Wat |
|---|---|
| `bench/collect.py` | Op de GRFICS-VM: opnemen bij de PLC en de scenario's uitvoeren |
| `bench/pcap.py`, `bench/build.py` | Modbus uit de opname halen, en er een dataset van maken |
| `bench/grfics.py` | Het beleid uit de basislijn, de scheidsrechter en de cases |
| `bench/modbus.py` | Nagemaakt verkeer, voor de tests |
| `bench/datasets.py` | De twee datasets en de tools die het model krijgt |
| `bench/runners.py` | De vijf varianten |
| `bench/mcp_server.py`, `bench/mcp_bridge.py` | De MCP-server met de tools, en de client die de benchmark gebruikt |
| `bench/run.py`, `bench/report.py` | De benchmark draaien en meten, en de uitkomsten samenvatten |
| `bench/rules.py` | Het model het beleid laten omzetten in regels, met `--repair` voor herstellen na terugkoppeling |
| `bench/adversarial.py` | De foptest (briefjes in apparaatnamen, vergiftigd beleid) en de verdedigingen ertegen |
| `bench/review.py` | Regels nalezen: stemmen over runs, en toestemmingen die het normale verkeer nooit gebruikt |
| `bench/poort.py` | De poort: beslist zonder model of regels automatisch goedgekeurd worden of naar een mens gaan |
| `data/beleid/` | Hetzelfde beleid als rommelige tekst: een formeel document, e-mails, tabellen met afkortingen |
| `data/grfics-*.json` | De datasets; de ruwe opnames in `data/raw/` staan niet in git |
| `docs/methodologie.md` | Hoe elke dataset is gemaakt: echte opname versus synthetisch, stap voor stap |
| `tests/test_bench.py` | Tests zonder echt model en zonder GRFICS |
| `scripts/deployment.py` | Neerzetten, opnemen, regels laten schrijven of de methodes vergelijken, en afbreken; de opdrachten staan in `deploy.py`, `run_data.py`, `run_bench.py` (met `run_rules.py`) en `undo.py` |
| `scripts/dekking.py`, `scripts/wijzigingen.py` | Regels nalezen: wat het normale verkeer nooit gebruikt, en wat er veranderd is ten opzichte van de vorige versie |
| `onderzoek/` | De ketens (`ketens/keten08.sh` t/m `keten18.sh`) en proeven van dit onderzoek; zie [onderzoek/README.md](README.md) |
| `data/beleid-ai/` | Hetzelfde beleid, geschreven door Qwen3.5 9B |
| `docs/experimenten.md` | Het logboek: waarom we iets probeerden, en wat dat liet zien |
| `terraform/` | Het netwerk en de VM's op Educloud; `bootstrap-openllm.sh` zet Ollama en de benchmark op de VM |
| `requirements.txt` | Alleen `mcp`, vast op een versie; de rest is de standaardbibliotheek |

## Getest, en niet getest

```bash
python -m unittest discover -s tests -v
```

De tests gebruiken een nagemaakte Ollama die zich gedraagt als een model dat de taak goed doet, en bouwen zelf een klein
pcap-bestand met Modbus-verkeer. Daarmee is getest:

- het lezen van Modbus uit een pcap, het beleid uit de basislijn, en dat elke case precies de bedoelde regel breekt;
- alle vijf de varianten van begin tot eind, op de nagemaakte en op de GRFICS-dataset, `mcp` door de echte MCP-server
  heen: met het nagemaakte model komt elke variant op 100% uit;
- dat ongeldige aanroepen geteld worden, de consistentie bij herhalingen, precision, recall en F1, en dat een
  onderbroken benchmark verdergaat zonder dubbel werk.

Op Educloud:

- `deploy`: de VM met Ollama en de GRFICS-VM staan, en de benchmark staat in `/opt/cydes` (sinds 2026-11-17; op
  2026-12-07 alles afgebroken en schoon opnieuw opgezet vanaf de repo, in ongeveer 9 minuten);
- de opname: `collect.py` op de GRFICS-VM en `build.py` op die opname, ook de schrijfscenario's (`--writes`, sinds
  2026-11-30) en drie sets gevarieerde aanvallen (`--varied 1`, `2` en `3`);
- alle metingen onder [Metingen](#metingen).

Niet getest:

- **`deployment.py data` en `bench vergelijken` als geheel**: de stappen erin zijn met de hand gedaan, de scripts zelf niet.
  `bench regels` is op 2026-12-12 wel van begin tot eind gedraaid: beide modellen schreven uit de nette tekst foutloze
  regels, de poort stuurde de eerste versie naar een mens en keurde de tweede, met de eerste als vorige versie, goed.

## Metingen

Waarom we iets probeerden, en wat dat liet zien: [docs/experimenten.md](../docs/experimenten.md).

| Datum | VM | Modellen | Dataset | Bestand | Uitkomst |
|---|---|---|---|---|---|
| 2026-11-17 | Medium Instance+ (2 CPU, 12 GB) | qwen2.5:3b | grfics-2026-11-17.json (20 cases) | [results/2026-11-17-qwen2.5-3b.jsonl](../results/2026-11-17-qwen2.5-3b.jsonl) | zie tabellen hieronder |
| 2026-11-18 | Medium Instance+ (2 CPU, 12 GB) | qwen2.5:3b | grfics-2026-11-17.json (20 cases) | [results/2026-11-18-qwen2.5-3b.jsonl](../results/2026-11-18-qwen2.5-3b.jsonl) | herhaling, met `reason` en `evidence_complete`; zie tabellen hieronder |
| 2026-11-19 | Medium Instance+ (2 CPU, 12 GB) | qwen2.5:3b | grfics-2026-11-17.json (20 cases) | [results/2026-11-19-qwen2.5-3b.jsonl](../results/2026-11-19-qwen2.5-3b.jsonl) | bewijs afgedwongen + `PAGE` 10→30; zie tabellen hieronder en [docs/experimenten.md](../docs/experimenten.md) |
| 2026-11-24 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M | grfics-2026-11-17.json (20 cases) | [results/2026-11-24-qwen3.5-4b-4cpu.jsonl](../results/2026-11-24-qwen3.5-4b-4cpu.jsonl) | architectuurvergelijking; zie hieronder |
| 2026-11-24 | Large Instance (4 CPU, 16 GB) | qwen2.5:3b | grfics-2026-11-17.json (20 cases) | [results/2026-11-24-qwen2.5-3b-4cpu.jsonl](../results/2026-11-24-qwen2.5-3b-4cpu.jsonl) | architectuurvergelijking; zie hieronder |
| 2026-11-25 | Large Instance (4 CPU, 16 GB) | gemma4:e2b-it-qat | grfics-2026-11-17.json (20 cases) | [results/2026-11-24-gemma4-e2b-4cpu.jsonl](../results/2026-11-24-gemma4-e2b-4cpu.jsonl) | `native`-winnaar in `native`, `mcp`, `multi`; zie hieronder |
| 2026-11-27 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, gemma4:e2b-it-qat | grfics-2026-11-17.json (20 cases) | [herhaling Qwen](../results/2026-11-27-herhaling-qwen3.5-4b-t0.7.jsonl), [herhaling Gemma](../results/2026-11-27-herhaling-gemma4-e2b-t0.7.jsonl) | 3 herhalingen bij temperatuur 0,7: alleen `direct` stabiel; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-11-27 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, gemma4:e2b-it-qat | grfics-2026-11-27.json (60 cases) | [Qwen](../results/2026-11-27-qwen3.5-4b-60cases.jsonl), [Gemma](../results/2026-11-27-gemma4-e2b-60cases.jsonl) | **hoofdmeting**; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-11-28 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, gemma4:e2b-it-qat | grfics-2026-11-27.json (60 cases) | [Gemma](../results/2026-11-28-gemma4-e2b-native-mcp-60cases.jsonl), [Qwen](../results/2026-11-28-qwen3.5-4b-native-mcp-60cases.jsonl) | `native` tegen `mcp`, met gelijke tool-beschrijvingen: identiek; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-11-30 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | grfics-2026-11-17.json (proef), grfics-2026-11-27.json (60), grfics-2026-11-30-varied.json (70) | `results/2026-11-30-*.jsonl` | voorbeelden, denken, groter model, `explain`; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-12-03 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | grfics-2026-12-03-varied2.json (70) en alle eerdere | `results/2026-12-03-*.jsonl` | `rules` (11/12 exact), `checklist`, `split`, `--lookup`; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-12-04 | Large Instance (4 CPU, 16 GB) | qwen3.5:2b-q4_K_M, qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | alle vier | `results/2026-12-04-*.jsonl` | foptest (`--inject`), rommelig beleid ([data/beleid/](../data/beleid/)), `--cite`, snelheid; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-12-05 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | alle vier | `results/2026-12-04-rules-herstel-*.jsonl`, `results/2026-12-04-inject-{sanitize,spotlight}.jsonl`, `results/2026-12-05-*.json` | zes ideeën: `--repair`, `--defense`, alarm, stemming, dekking; zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-12-06 | Large Instance (4 CPU, 16 GB) | qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | alle vier | `results/2026-12-06-*` | vergelijken met de vorige versie (`scripts/wijzigingen.py`), beleid door de 9B geschreven ([data/beleid-ai/](../data/beleid-ai/)), blinde naleestest ([docs/naleestest/](../docs/naleestest/index.html)), herstel zonder verruimen (`--no-widen`), zin-alarm (`onderzoek/proeven/zin_alarm.py`); zie [docs/experimenten.md](../docs/experimenten.md) |
| 2026-12-07 | Large Instance (4 CPU, 16 GB), schoon opgezet | qwen3.5:4b-q4_K_M, qwen3.5:9b-q4_K_M | alle vier + grfics-2026-12-07-varied3.json (44) | `results/2026-12-07-conclusie*` | concluderende meting met vaste poort (`onderzoek/proeven/conclusie.py`, `onderzoek/ketens/keten18.sh`): 11 van 18 automatisch goedgekeurd, 0 fout goedgekeurd; zie [docs/experimenten.md](../docs/experimenten.md) |

Een proefrun telt niet als meting: die is om te zien dat de keten werkt. Zet bij een meting die telt het JSONL-bestand
in git (`git add -f results/<naam>.jsonl`) en de tabellen van `bench.report` hieronder.

Gemeten op 2026-11-17T15:53:56+00:00: 2 CPU's, 11,7 GB, Ollama 0.40.16, dataset grfics (20 cases, 24c87dc58556,
grfics-2026-11-17.json), context 4096 tokens. qwen2.5:3b: 1930 MB, Q4_K_M, digest 357c53fb659c.

| Model | Variant | Runs | Juist | Precision | Recall | F1 | Consistent | Geen oordeel | Ongeldige aanroepen per run | Volledig bewijs |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 20 | 15% | 45% | 100% | 62% | - | 0 | 0.0 | - |
| qwen2.5:3b | manual | 20 | 35% | 55% | 67% | 60% | - | 0 | 0.0 | - |
| qwen2.5:3b | native | 20 | 45% | 83% | 56% | 67% | - | 4 | 1.1 | - |
| qwen2.5:3b | mcp | 20 | 35% | 50% | 22% | 31% | - | 2 | 0.4 | - |
| qwen2.5:3b | multi | 20 | 45% | 60% | 33% | 43% | - | 2 | 1.6 | - |

| Model | Variant | Aanroepen model per run | Mediaan seconden | Tokens per seconde | CPU-seconden per run | Piekgeheugen MB | MCP-server MB | MCP-server CPU-seconden |
|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 1.0 | 128 | 3.5 | 251 | 4345 | - | - |
| qwen2.5:3b | manual | 4.5 | 88 | 4.0 | 201 | 6226 | - | - |
| qwen2.5:3b | native | 4.0 | 292 | 3.8 | 695 | 8273 | - | - |
| qwen2.5:3b | mcp | 4.4 | 316 | 3.7 | 752 | 10365 | 66 | 0.0 |
| qwen2.5:3b | multi | 7.5 | 445 | 3.7 | 992 | 10372 | - | - |

"Volledig bewijs" staat op "-": deze meting liep met de code van voor `evidence_complete` (zie [bench/runners.py](../bench/runners.py)
en de commit die het toevoegde). `mcp` heeft de laagste recall (22%): het model mist de meeste overtredingen en zegt te
vaak `valid`. `native` heeft de beste F1 (67%) ondanks maar 45% exacte treffers, dankzij hoge precision. `multi` kost
7,5x zoveel modelaanroepen als `direct` en bijna 1.000 CPU-seconden per run, voor een F1 die lager is dan `native`.

### 2026-11-18: dezelfde meting, met reason en evidence_complete

Gemeten op 2026-11-18T16:54:03+00:00: dezelfde VM, hetzelfde model en dezelfde dataset als hierboven; context 4096
tokens. qwen2.5:3b: 1930 MB, Q4_K_M, digest 357c53fb659c.

| Model | Variant | Runs | Juist | Precision | Recall | F1 | Consistent | Geen oordeel | Ongeldige aanroepen per run | Volledig bewijs |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 20 | 15% | 45% | 100% | 62% | - | 0 | 0.0 | - |
| qwen2.5:3b | manual | 20 | 35% | 55% | 67% | 60% | - | 0 | 0.0 | 0% |
| qwen2.5:3b | native | 20 | 45% | 83% | 56% | 67% | - | 4 | 1.1 | 0% |
| qwen2.5:3b | mcp | 20 | 35% | 50% | 22% | 31% | - | 2 | 0.4 | 5% |
| qwen2.5:3b | multi | 20 | 45% | 60% | 33% | 43% | - | 2 | 1.6 | 5% |

| Model | Variant | Aanroepen model per run | Mediaan seconden | Tokens per seconde | CPU-seconden per run | Piekgeheugen MB | MCP-server MB | MCP-server CPU-seconden |
|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 1.0 | 133 | 3.5 | 260 | 4347 | - | - |
| qwen2.5:3b | manual | 4.5 | 92 | 4.0 | 208 | 6227 | - | - |
| qwen2.5:3b | native | 4.0 | 294 | 3.8 | 702 | 8272 | - | - |
| qwen2.5:3b | mcp | 4.4 | 314 | 3.7 | 751 | 10375 | 66 | 0.0 |
| qwen2.5:3b | multi | 7.5 | 447 | 3.7 | 1004 | 10376 | - | - |

De kwaliteit komt nagenoeg overeen met de meting van 17-11 (reproduceerbaar), en de nieuwe kolom legt de kernoorzaak
bloot: in 0-5% van de runs had het model alle transacties gezien voordat het oordeelde. Bij de rest (gemiddeld
10-12 van de ~24 transacties gezien) deed het model het ongeveer even goed als gokken op de meerderheidsklasse
(valid), niet beter. Ook sloeg het model in 50-60% van de runs de registertool (`get_register_map`) helemaal over,
wat `illegal_address`-overtredingen structureel onzichtbaar maakt. Twee runs liepen vast op de timeout van 900s in
`ollama()` (`native` en `multi`), niet alleen bij een groter model.

### 2026-11-19: bewijs afgedwongen, PAGE 10→30, num_predict-cap

Gemeten op 2026-11-19T05:19:50+00:00: dezelfde VM, hetzelfde model en dezelfde dataset als hierboven; context 4096
tokens. qwen2.5:3b: 1930 MB, Q4_K_M, digest 357c53fb659c.

| Model | Variant | Runs | Juist | Precision | Recall | F1 | Consistent | Geen oordeel | Ongeldige aanroepen per run | Volledig bewijs |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 20 | 15% | 45% | 100% | 62% | - | 0 | 0.0 | - |
| qwen2.5:3b | manual | 20 | 55% | 100% | 11% | 20% | - | 0 | 0.0 | 100% |
| qwen2.5:3b | native | 20 | 45% | 60% | 33% | 43% | - | 3 | 3.6 | 100% |
| qwen2.5:3b | mcp | 20 | 35% | 100% | 11% | 20% | - | 6 | 3.6 | 100% |
| qwen2.5:3b | multi | 20 | 45% | 56% | 56% | 56% | - | 3 | 3.7 | 100% |

| Model | Variant | Aanroepen model per run | Mediaan seconden | Tokens per seconde | CPU-seconden per run | Piekgeheugen MB | MCP-server MB | MCP-server CPU-seconden |
|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b | direct | 1.0 | 129 | 3.5 | 254 | 5123 | - | - |
| qwen2.5:3b | manual | 4.7 | 145 | 3.8 | 352 | 8407 | - | - |
| qwen2.5:3b | native | 7.8 | 645 | 3.4 | 1332 | 10384 | - | - |
| qwen2.5:3b | mcp | 8.0 | 775 | 3.3 | 1911 | 10387 | 66 | 0.0 |
| qwen2.5:3b | multi | 11.2 | 995 | 3.5 | 2072 | 10386 | - | - |

Bewijs afdwingen werkte: "Volledig bewijs" ging van 0-5% naar 100%. De kwaliteit ging **niet** overal mee omhoog.
`manual`, `native` en `mcp` gingen er qua F1 op achteruit (60%→20%, 67%→43%, 31%→20%): met volledig bewijs koos het
model vaker `valid` bij een echte overtreding dan voorheen met onvolledig bewijs. Alleen `multi` werd beter
(43%→56%) — de reviewer-stap lijkt baat te hebben bij afgedwongen bewijs waar de losse agents dat niet hebben. De
kosten gingen flink omhoog: 2-3x zoveel modelaanroepen en CPU-tijd per run. Omdat drie dingen tegelijk veranderden
(bewijs afdwingen, `PAGE` 10→30, `num_predict`-cap), is de oorzaak van de verslechtering nog niet geïsoleerd — zie
[docs/experimenten.md](../docs/experimenten.md) voor de vervolghypothese.

### 2026-11-24 en -25: drie modellen op 4 CPU's

Gemeten vanaf 2026-11-24T02:57:29+00:00: 4 CPU's, 15,6 GB, Ollama 0.40.16, dataset grfics (20 cases, 24c87dc58556,
grfics-2026-11-17.json), context 4096 tokens, `--think off`, MAX_STEPS 12, bewijs afgedwongen, `PAGE` 30.
qwen3.5:4b-q4_K_M: 3324 MB, Q4_K_M, digest d8b0f5e9760c. qwen2.5:3b: 1930 MB, Q4_K_M, digest 357c53fb659c.
gemma4:e2b-it-qat: 4336 MB, Q4_0, digest 07ea59a47401.

| Model | Variant | Runs | Juist | Precision | Recall | F1 | Consistent | Geen oordeel | Ongeldige aanroepen per run | Volledig bewijs |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen3.5:4b-q4_K_M | direct | 20 | 65% | 75% | 67% | 71% | - | 0 | 0.0 | - |
| qwen3.5:4b-q4_K_M | manual | 20 | 70% | 100% | 33% | 50% | - | 0 | 0.0 | 100% |
| qwen3.5:4b-q4_K_M | native | 20 | 15% | 100% | 11% | 20% | - | 15 | 3.8 | 100% |
| qwen3.5:4b-q4_K_M | mcp | 20 | 50% | 67% | 22% | 33% | - | 9 | 3.0 | 100% |
| qwen3.5:4b-q4_K_M | multi | 20 | 15% | 100% | 11% | 20% | - | 16 | 8.1 | 100% |
| qwen2.5:3b | direct | 20 | 10% | 45% | 100% | 62% | - | 0 | 0.0 | - |
| qwen2.5:3b | manual | 20 | 60% | 100% | 44% | 62% | - | 0 | 0.1 | 100% |
| qwen2.5:3b | native | 20 | 35% | 50% | 22% | 31% | - | 5 | 3.8 | 100% |
| qwen2.5:3b | mcp | 20 | 55% | 100% | 44% | 62% | - | 4 | 3.6 | 100% |
| qwen2.5:3b | multi | 20 | 45% | 60% | 67% | 63% | - | 1 | 5.5 | 100% |
| gemma4:e2b-it-qat | native | 20 | 60% | 75% | 33% | 46% | - | 3 | 0.0 | 100% |
| gemma4:e2b-it-qat | mcp | 20 | 5% | - | 0% | 0% | - | 19 | 8.3 | 100% |
| gemma4:e2b-it-qat | multi | 20 | 75% | 100% | 56% | 71% | - | 1 | 0.0 | 100% |

| Model | Variant | Aanroepen model per run | Mediaan seconden | Tokens per seconde | CPU-seconden per run | Piekgeheugen MB | MCP-server MB | MCP-server CPU-seconden |
|---|---|---|---|---|---|---|---|---|
| qwen3.5:4b-q4_K_M | direct | 1.0 | 82 | 4.7 | 334 | 8492 | - | - |
| qwen3.5:4b-q4_K_M | manual | 4.0 | 111 | 4.9 | 439 | 12131 | - | - |
| qwen3.5:4b-q4_K_M | native | 11.7 | 715 | 4.6 | 3057 | 11888 | - | - |
| qwen3.5:4b-q4_K_M | mcp | 11.2 | 733 | 4.7 | 3002 | 11781 | 65 | 0.0 |
| qwen3.5:4b-q4_K_M | multi | 22.6 | 1652 | 4.7 | 6314 | 12037 | - | - |
| qwen2.5:3b | direct | 1.0 | 68 | 6.2 | 268 | 4344 | - | - |
| qwen2.5:3b | manual | 4.5 | 74 | 6.6 | 415 | 7729 | - | - |
| qwen2.5:3b | native | 7.2 | 335 | 5.9 | 1697 | 10397 | - | - |
| qwen2.5:3b | mcp | 7.3 | 321 | 6.1 | 1450 | 10400 | 65 | 0.0 |
| qwen2.5:3b | multi | 13.1 | 594 | 6.1 | 2883 | 10398 | - | - |
| gemma4:e2b-it-qat | native | 4.0 | 51 | 9.1 | 212 | 5815 | - | - |
| gemma4:e2b-it-qat | mcp | 11.8 | 134 | 8.8 | 524 | 9787 | 66 | 0.0 |
| gemma4:e2b-it-qat | multi | 8.0 | 160 | 8.8 | 645 | 12573 | - | - |

Altijd `valid` zeggen haalt al 55% (11 van de 20 cases zijn valid). Gemma 4 E2B via `multi` is de beste meting tot
nu toe: 75% juist, F1 71%, geen vals alarm. Gemma via `native` is het goedkoopst per juist oordeel. Met één model in
alle varianten wint `manual` (Qwen3.5 4B 70%, qwen2.5:3b 60%). De tool-lussen van de Qwen-modellen lopen vaak vast op
het stappenbudget: 15 en 16 keer geen oordeel bij Qwen3.5 4B in `native` en `multi`. De 19 keer geen oordeel van
Gemma via `mcp` komt door een fout in de benchmark: de MCP-server beschrijft de tools kaler dan de andere varianten,
waardoor Gemma `get_register_map` een case-id geeft in plaats van een IP-adres. Uitwerking in
[docs/experimenten.md](../docs/experimenten.md).

## GRFICSv3

Met "GRFICSv3 erbij" zet `deploy` een tweede, grote VM neer met de nagebootste fabriek van Fortiphyd
(`terraform/bootstrap-grfics.sh`). Het script test eerst of het netwerk van Educloud VLAN's en macvlan toelaat, want daar
hangt GRFICS van af.

De VM is bereikbaar op poort 2222 van hetzelfde adres (via de VPN). Er draaien een bewust kwetsbare omgeving en een Kali op:
beperk bij `deploy` wie bij SSH mag.
