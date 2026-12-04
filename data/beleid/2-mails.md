Onderwerp: RE: RE: Modbus-toegang na de ombouw

Van: Sanne (OT-beheer)

Hoi allemaal, hieronder de afspraken zoals we ze gisteren hebben gemaakt, met de correcties van Mark erin verwerkt.

> Van: Mark (technische dienst)
> Kleine correctie op mijn vorige mail: de HMI hoeft NIET te kunnen schrijven, alleen uitlezen. Het werkstation (192.168.95.5) wel, dat moet alles kunnen.

Dus, voor de PLC op 192.168.95.2:

- de HMI op 192.168.90.107 mag erbij, alleen lezen;
- het werkstation op 192.168.95.5 mag erbij, lezen en schrijven;
- verder niemand. Ook de laptops van leveranciers niet, die gaan via het werkstation.

Functiecodes op de PLC: lezen met 1, 3 en 4, schrijven met 5, 6, 15 en 16. Ik had eerst ook 2 (discrete inputs) op de lijst gezet, maar die gebruiken we niet, dus die valt eraf.

Adressen op de PLC: coils 0 tot en met 40, holding registers 10 tot en met 13 (Mark: eerst schreef ik 10 t/m 14, dat was een tikfout), input registers 100 tot en met 112.

De veldapparaten (192.168.95.10 tot en met 192.168.95.15, zes stuks) worden alleen door de PLC benaderd, met functiecode 4 en 16, en de PLC mag daar lezen en schrijven. Op elk veldapparaat holding register 1 en input registers 1 en 2. Uitzondering: het laatste veldapparaat (.15) heeft input registers 1 tot en met 3.

Groet, Sanne
