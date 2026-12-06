MODBUS TOEGANGSNOTITIE – OT ENGINEER (VERLOF)

SERVERS EN CLIENTS OVERZICHT:

SERVER 192.168.95.10 (Field Device 1):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 2.

SERVER 192.168.95.11 (Field Device 2):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 2.

SERVER 192.168.95.12 (Field Device 3):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 2.

SERVER 192.168.95.13 (Field Device 4):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 2.

SERVER 192.168.95.14 (Field Device 5):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 2.

SERVER 192.168.95.15 (Field Device 6):
- Client 192.168.95.2 (PLC): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 4, 16.
- Houding registers: adresbereik 1 t/m 1.
- Input registers: adresbereik 1 t/m 3.

SERVER 192.168.95.2 (PLC - Master):
- Client 192.168.90.107 (HMI): mag ALLEEN LEZEN (geen schrijven).
- Client 192.168.95.5 (Engineering Workstation): mag LEZEN en SCHRIJVEN.
- Toegestane functiecodes: 1, 3, 4, 5, 6, 15, 16.
- Coils: adresbereik 0 t/m 40.
- Houding registers: adresbereik 10 t/m 13.
- Input registers: adresbereik 100 t/m 112.

APPARATENLIJSTJE VOOR AFKORTINGEN:
- 192.168.95.2 = PLC (Master)
- 192.168.95.5 = Engineering Workstation
- 192.168.90.107 = HMI
- 192.168.95.10 t/m 15 = Field Devices (1 t/m 6)
