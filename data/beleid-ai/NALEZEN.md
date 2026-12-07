# Nagelezen: de beleidsteksten die Qwen3.5 9B schreef (2026-12-06)

Geschreven door `onderzoek/proeven/beleid_schrijven.py` (keten15, temperatuur 0,7) uit alleen de regels als JSON. Nagelezen
tegen het echte beleid; niets verbeterd. Afwijkingen:

| Tekst | Klopt het? | Afwijkingen en rommel |
|---|---|---|
| `overdracht.md` | ja, volledig | Weinig rommelig: een nette lijst per server. De gevraagde bijnamen en korte zinnen liet het model weg. "Houding registers" in plaats van holding registers. |
| `chat.md` | ja, af te leiden | Noemt de veldapparaten "deze vijf servers" (het zijn er zes) en telt later "vier field devices" plus "het vijfde". Bij veldapparaat 6 eerst "adressen 1 en 3", in de samenvatting "1 tot 3". Functiecode 4 heet ten onrechte "Read Holding Registers". Geen echt gesprek tussen drie mensen, maar één stem met een correctie. |
| `wijzigingsverzoek.md` | ja, met een tegenstrijdigheid | In een verwarde opmerking bij de HMI staat ook functiecode 2, die niet in het beleid staat; elders staat twee keer de juiste lijst [1, 3, 4, 5, 6, 15, 16] voor de PLC. Functies per client in plaats van per server. Verkeerde namen bij functiecodes (3 heet "coils schrijven"). |

Zo rommelig als gevraagd werd alleen het wijzigingsverzoek; de andere twee zijn netter dan de teksten in
`data/beleid/`. Wel zijn ze door een ander geschreven dan Claude, en twee bevatten fouten die een mens ook maakt.
