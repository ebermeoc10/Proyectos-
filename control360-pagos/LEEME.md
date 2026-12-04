# CONTROL360 · Corregir un pago mal digitado

Botón **Corregir** junto a **Anular** en *Pagos y recibos* (solo super y admin, igual que Anular).
Cambia monto, forma de pago, código del comprobante y fecha.

- No borra nada: anula el abono completo (todas sus cuotas), libera su código de
  transferencia/depósito (la referencia vieja queda con "[corregido]") y registra el abono correcto,
  primero en las mismas facturas y lo que sobre en las siguientes pendientes.
- Recibo nuevo y auditoría `correct_payment` con cómo estaba, cómo quedó y el motivo.
- Contabilidad se ajusta sola (lee los pagos vigentes). La factura electrónica SRI ya emitida no cambia.

## Instalado en PythonAnywhere (4-dic-2026)

- `/home/Habita360/control360/pagos/corregir_pago.py`
- Bloque "CONTROL360 · Corregir pagos" en el WSGI (respaldo: `pagos/wsgi_respaldo_pagos.py`).
- Enlace "Corregir" en `templates/dashboard.html` (respaldo: `dashboard_respaldo_corregir.html`).

## Prueba

```
python prueba.py
```
