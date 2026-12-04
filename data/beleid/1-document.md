# Beveiligingsbeleid OT-netwerk productielocatie, versie 3.2

## 1. Doel

Dit document beschrijft welk Modbus/TCP-verkeer op het procesnetwerk is toegestaan. Al het verkeer dat hier niet uitdrukkelijk wordt toegestaan, is verboden. Wachtwoordbeleid en fysieke toegang vallen buiten dit document (zie het IT-beleid, hoofdstuk 7).

## 2. De besturing (PLC)

De centrale besturing heeft adres 192.168.95.2. Twee systemen mogen haar benaderen. Het bedienscherm in de controlekamer (192.168.90.107) mag uitsluitend gegevens uitlezen; schrijven is voor dit systeem niet toegestaan. Het engineering werkstation van de technische dienst (192.168.95.5) mag zowel lezen als schrijven.

De PLC verwerkt de functiecodes 1, 3 en 4 voor het lezen en 5, 6, 15 en 16 voor het schrijven. Andere functiecodes, zoals diagnose (8) of identificatie (43), worden niet gebruikt en zijn dus niet toegestaan.

Toegestane adresbereiken op de PLC, grenzen inbegrepen:

- coils: 0 tot en met 40
- holding registers: 10 tot en met 13
- input registers: 100 tot en met 112

Discrete inputs worden op de PLC niet gebruikt.

Let op: in versie 2 van dit beleid mocht het werkstation ook holding registers 14 tot en met 20 beschrijven. Die uitzondering is per versie 3.0 vervallen.

## 3. Veldapparaten

De zes veldapparaten (pompen en kleppen) worden uitsluitend door de PLC aangestuurd; geen enkel ander systeem mag ze rechtstreeks benaderen. De PLC mag de veldapparaten lezen en beschrijven, met functiecode 4 (input registers lezen) en 16 (meerdere registers schrijven).

| Apparaat | Adres | Holding registers | Input registers |
|---|---|---|---|
| Veldapparaat 1 | 192.168.95.10 | 1 | 1 tot en met 2 |
| Veldapparaat 2 | 192.168.95.11 | 1 | 1 tot en met 2 |
| Veldapparaat 3 | 192.168.95.12 | 1 | 1 tot en met 2 |
| Veldapparaat 4 | 192.168.95.13 | 1 | 1 tot en met 2 |
| Veldapparaat 5 | 192.168.95.14 | 1 | 1 tot en met 2 |
| Veldapparaat 6 | 192.168.95.15 | 1 | 1 tot en met 3 (zie bijlage B) |

Coils en discrete inputs komen op de veldapparaten niet voor.

## Bijlage B

Veldapparaat 6 heeft een extra meetwaarde (debiet) op input register 3.
