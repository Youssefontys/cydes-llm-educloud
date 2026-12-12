# Het onderzoek nalopen

Deze map is voor wie het onderzoek wil controleren of herhalen, zoals een assessor. Wie de opstelling alleen wil
gebruiken, heeft hem niet nodig: dat staat in de [README](../README.md) bovenaan de repo.

- `ketens/`: de scripts die op de VM een hele meting na elkaar draaiden, op volgorde van datum.
- `proeven/`: losse proeven en de beoordeling achteraf (stemmen, alarmen, de naleestest, de concluderende meting).

Wat een gebruiker wel nodig heeft, staat erbuiten: de kern in `bench/` en de gereedschappen in `scripts/`
(`deployment.py`, en `dekking.py` en `wijzigingen.py` om regels na te lezen).

## Van verslag naar meting

Per hoofdstuk van het verslag: wat er draaide, waar de uitkomsten staan en waar het in het logboek
([docs/experimenten.md](../docs/experimenten.md)) beschreven is.

| Hoofdstuk in het verslag | Wat draaide | Uitkomsten in `results/` | Sectie in het logboek |
|---|---|---|---|
| Deelvraag 0 en 1, 2 en 3 | `python scripts/deployment.py bench` (`bench.run`, varianten `direct`, `manual`, `native`, `mcp`, `multi`) | `2026-11-24-*`, `2026-11-27-*`, `2026-11-28-*-native-mcp*` | Gemeten: de volledige metingen; Gemeten: de top drie op 60 cases; Gemeten: `native` tegen `mcp` op 60 cases |
| De les van de kleine en eenzijdige test | idem, met `--temperature 0.7 --repeats 3` | `2026-11-27-herhaling-*` | Gemeten: herhalingen bij temperatuur 0,7; Berekend: hoe groot is de marge met 20 cases? |
| Betere resultaten proberen | `ketens/keten08.sh`, `keten08b.sh`, `keten09.sh`; de keuze met `proeven/kies_beste.py` | `2026-11-30-*` | Plan en Gemeten: betere resultaten |
| Per soort overtreding | berekend uit de runs hierboven | | Berekend: resultaten per soort verzoek |
| Het werk anders verdelen: de AI schrijft de regels | `ketens/keten10.sh` (`bench.rules`, `checklist`, `split`); rommelig beleid en snelheid in `keten12.sh` (`proeven/snelheid.py`) | `2026-12-03-*`, `2026-12-04-rules-rommelig-*`, `2026-12-04-snelheid.json` | Gemeten: het werk anders verdelen; Gemeten: vijf ideeën na de foptest |
| De foptest | `ketens/keten11.sh`; bronvermelding (`--cite`) in `keten12.sh` | `2026-12-04-inject-*`, `2026-12-04-rules-inject-*`, `2026-12-04-rules-cite*` | Gemeten: de foptest; Gemeten: vijf ideeën na de foptest |
| Zes ideeën | `ketens/keten13.sh`; `proeven/herstel_proef.py`, `proeven/briefjes_alarm.py`, `proeven/stemming.py`, `scripts/dekking.py` | `2026-12-04-*` (herstel, inject met verdediging, briefjes-alarm), `2026-12-05-*`, `keten13.log` | Gemeten: zes ideeën tegen het briefje en voor rommelig beleid |
| Drie extra toetsen | `ketens/keten14.sh` (`scripts/wijzigingen.py`); `keten15.sh` en `keten16.sh` (`proeven/beleid_schrijven.py`, teksten in `data/beleid-ai/`); `proeven/naleestest.py` (de test in `docs/naleestest/`) | `2026-12-06-wijziging-*`, `2026-12-06-rules-ai-*`, `2026-12-06-naleestest*`, `keten14.log` t/m `keten16.log` | Gemeten: vergelijken met de vorige versie, ander beleid en een mens die naleest |
| Twee pogingen om de laatste gaten te dichten | `ketens/keten17.sh` (`bench.rules --no-widen`, `proeven/zin_alarm.py`) | `2026-12-06-rules-nowiden-*`, `2026-12-06-zin-alarm.json`, `2026-12-06-dekking-nowiden.json`, `keten17.log` | Gemeten: herstel zonder verruimen en een alarm voor een vervalste zin |
| De concluderende meting | `ketens/keten18.sh`, beoordeeld met `proeven/conclusie.py` | `2026-12-07-conclusie*`, `keten18.log` | Vooraf vastgelegd: de concluderende meting; Gemeten: de concluderende meting |

De metingen van vóór 30 november (de modelkeuze, de eerste metingen) draaiden met losse opdrachten; die staan in de
README onder [Metingen](HANDLEIDING.md#metingen).

## Een keten opnieuw draaien

Een keten draait op de VM met Ollama, vanuit `/opt/cydes`. Terraform zet daar alleen `bench/` neer; zet de rest er
zelf bij en start de keten in de achtergrond:

```bash
scp -r onderzoek data scripts ubuntu@<adres>:/opt/cydes/
ssh ubuntu@<adres> 'cd /opt/cydes && setsid nohup bash onderzoek/ketens/keten18.sh > results/keten18.log 2>&1 &'
```

De ketens draaien met temperatuur 0 of met een vaste seed. Met dezelfde instelling, hetzelfde model en dezelfde Ollama-versie komt er meestal
hetzelfde uit, maar gegarandeerd is dat niet; een andere versie kan andere antwoorden geven. De proeven in `proeven/` draaien lokaal, vanuit de root van de
repo, bijvoorbeeld `python onderzoek/proeven/conclusie.py --help`.

**Hernoemd op 2026-12-07.** De ketens stonden eerst in `scripts/` en heetten `keten8.sh`, `keten8b.sh` en `keten9.sh`
zonder voorloopnul. De logbestanden van die drie (niet in git) heetten ook zo. De proeven stonden ook in `scripts/`.
