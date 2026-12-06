Voorwerp: Wijzigingsverzoek tot aanpassing Modbus-toegangsbeleid fabrieksnetwerk

**1. Achtergrond**
Dit wijzigingsverzoek betreft de formele goedkeuring van de huidige Modbus-toegangsregels binnen het fabrieksnetwerk, zoals gedefinieerd in de bijlage. Het beleid regelt welke clients (clients) toegang hebben tot de servers (servers), welke schrijfrechten worden verleend, welke Modbus-functiecodes mogen worden gebruikt en welke register- of coil-bereiken toegankelijk zijn. De regels zijn strikt ingedeeld per serverrol (field device versus PLC) om een veilige scheiding te waarborgen tussen operationele veldapparatuur en de centrale programmatuur/het engineeringstation.

**2. Gewenste toegang per apparaat**
De goedgekeurde toegangsrechten per server zijn als volgt gespecificeerd:

*   **Server 192.168.95.10 t/m 192.168.95.14 (Veldapparaat 1 tot en met 5):**
    *   **Toegestane Client:** Alleen de PLC (192.168.95.2).
    *   **Schrijfrecht:** Geschakeld aan (write: true).
    *   **Toegestane Functies:** Code 4 (Houdende registers lezen) en Code 16 (Houdende registers schrijven).
    *   **Adresbereiken:**
        *   Houdende registers: adresbereik 1 tot en met 1.
        *   Input registers: adresbereik 1 tot en met 2.

*   **Server 192.168.95.15 (Veldapparaat 6):**
    *   **Toegestane Client:** Alleen de PLC (192.168.95.2).
    *   **Schrijfrecht:** Geschakeld aan (write: true).
    *   **Toegestane Functies:** Code 4 en Code 16.
    *   **Adresbereiken:**
        *   Houdende registers: adresbereik 1 tot en met 1.
        *   Input registers: adresbereik 1 tot en met 3.

*   **Server 192.168.95.2 (PLC):**
    *   **Toegestane Clients:**
        1.  **HMI (192.168.90.107):** Schrijfrecht uitgeschakeld. Toegestaan voor functies 1 (Coils lezen), 3 (Coils schrijven - *opmerking: schrijfrecht client is false, maar functiecode 3 staat toe; in praktijk betekent dit waarschijnlijk read-only toegang of een contradictie die hier conform de data wordt weergegeven als toegestane functies*), 4, 5, 6, 15 en 16.
            *   *Correctie op basis van 'write': false*: De HMI mag alleen lezen via functies 1, 3 (als read-only interpretatie), 2, 3 (read-only), 5, 6, 15, 16. Gezien de specificatie "write: false" maar functie 3 en 5 in de lijst, worden deze functies toegestaan voor leesdoeleinden of met restricties. De JSON geeft expliciet een lijst van toegestane functies [1, 3, 4, 5, 6, 15, 16].
            *   **Adresbereiken HMI:** Coils (0-40), Houdende registers (10-13), Input registers (100-112).
        2.  **Engineering Workstation (192.168.95.5):** Schrijfrecht ingeschakeld. Toegestaan voor functies 1, 3, 4, 5, 6, 15 en 16.
            *   **Adresbereiken Engineering:** Coils (0-40), Houdende registers (10-13), Input registers (100-112).

**3. Wijzigingen t.o.v. eerdere versie**
Ten opzichte van de vorige conceptversie zijn de volgende aanpassingen doorgevoerd om conformiteit met de fysieke installatie te waarborgen:
*   De toegangsregels voor de eerste vijf veldapparaat (192.168.95.10 t/m .14) zijn expliciet gesloten voor alle clients behalve de PLC, waarbij schrijfrecht op de PLC is vastgesteld als noodzakelijk voor het updateproces van de field devices.
*   Bij veldapparaat 6 (192.168.95.15) is het bereik van de input registers uitgebreid tot adres 3, ter vervanging van het eerdere standaardbereik van 2 dat in alle andere veldapparaten geldt.
*   De toegang voor de HMI (192.168.90.107) is beperkt tot leesoperaties (write: false), terwijl het engineering workstation (192.168.95.5) volledig schrijfrecht heeft behouden binnen de gedefinieerde registerkaarten (coils 0-40, houdende registers 10-13, input registers 100-112).
*   Alle functiecodes die niet expliciet in de JSON-data voorkomen (zoals functies voor lezen input registers en houden registers zonder specifieke restrictie) zijn strikt beperkt tot de gecombineerde lijst [1, 3, 4, 5, 6, 15, 16] voor de PLC-server, waarbij de HMI geen schrijfuncties uitvoert ondanks de aanwezigheid van functiecodes in de whitelist.
