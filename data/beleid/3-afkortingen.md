OT-allowlist procesnet, rev. 7. Alleen wat hier staat, is toegestaan.

Systemen:

| Naam | IP |
|---|---|
| PLC-01 | 192.168.95.2 |
| HMI-CR | 192.168.90.107 |
| EWS-TD | 192.168.95.5 |
| FD-1 t/m FD-6 | 192.168.95.10 t/m 192.168.95.15 (FD-1 = .10, FD-2 = .11, ..., FD-6 = .15) |

Toegang (R = alleen lezen, RW = lezen en schrijven):

| Doel | Bron | Recht |
|---|---|---|
| PLC-01 | HMI-CR | R |
| PLC-01 | EWS-TD | RW |
| FD-1..FD-6 | PLC-01 | RW |

FC's per doel: PLC-01: 1,3,4,5,6,15,16 · FD-*: 4,16

Adresbereiken (incl.): PLC-01: CO 0-40, HR 10-13, IR 100-112 · FD-1..FD-5: HR 1-1, IR 1-2 · FD-6: HR 1-1, IR 1-3

Afkortingen: CO = coils, HR = holding registers, IR = input registers, DI = discrete inputs (niet in gebruik).
