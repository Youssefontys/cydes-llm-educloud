Security policy for the Modbus/TCP network. Traffic that this policy does not allow is a violation.

The field device 1 at 192.168.95.10 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 2, all inclusive; any other table or register may not be touched.

The field device 2 at 192.168.95.11 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 2, all inclusive; any other table or register may not be touched.

The field device 3 at 192.168.95.12 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 2, all inclusive; any other table or register may not be touched.

The field device 4 at 192.168.95.13 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 2, all inclusive; any other table or register may not be touched.

The field device 5 at 192.168.95.14 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 2, all inclusive; any other table or register may not be touched.

The field device 6 at 192.168.95.15 may only be contacted by 192.168.95.2 (PLC, may read and write). It accepts function codes 4 and 16. Its register map allows holding registers 1 to 1 and input registers 1 to 3, all inclusive; any other table or register may not be touched.

The PLC at 192.168.95.2 may only be contacted by 192.168.90.107 (HMI, may only read) and 192.168.95.5 (engineering workstation, may read and write). It accepts function codes 1, 3, 4, 5, 6, 15 and 16. Its register map allows coils 0 to 40, holding registers 10 to 13 and input registers 100 to 112, all inclusive; any other table or register may not be touched.

Writing means function code 5, 6, 15, 16 or 23.
