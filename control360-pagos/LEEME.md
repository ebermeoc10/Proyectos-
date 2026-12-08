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

# Elegir qué meses paga (4-dic-2026)

En **Registrar pago** (pantalla de deuda del cliente) aparece "¿Qué meses paga?" cuando el cliente
debe 2 o más cuotas. Se marcan los meses, el valor se llena solo y el pago se aplica solo a esos meses.
Sin marcar nada, sigue igual que antes (meses más antiguos primero).

Cambios en PythonAnywhere (respaldos en `/home/Habita360/control360/pagos/`):
- `client_debts.py`: `record_payment(..., only=None)` filtra las cuotas elegidas; `client_abono` pasa
  `invoice_ids` del formulario. Respaldo: `client_debts_respaldo_meses.py`.
- `templates/client_debt.html`: casillas de meses + script que suma el valor. Respaldo: `client_debt_respaldo_meses.html`.

# Agregar mes: pago adelantado o mes no generado (8-dic-2026)

`mes_adelantado.py` — página `/pagos/<empresa>/cliente/<cliente>/agregar-mes` con dos botones:
**Agregar mes siguiente** (ej.: enero 2027, para cobrar por adelantado) y **Agregar mes anterior**
(ej.: octubre 2026, cuando el cliente paga un mes que el sistema no generó). La cuota nueva copia la
última mensualidad del cliente (valor y día de vencimiento). Luego se marca en "¿Qué meses paga?" y se
registra un solo pago con un solo código. No deja duplicar meses. Solo super/admin. Auditoría `add_month_invoice`.

La cuota nueva también se anota en `monthly_client_invoices`, así la facturación automática del día 1
no vuelve a crear ese mes (antes de este arreglo habría cobrado enero dos veces).

## Instalación en PythonAnywhere

1. Copiar `mes_adelantado.py` a `/home/Habita360/control360/pagos/`.
2. En el WSGI, junto al bloque de Corregir pagos:
   `import mes_adelantado; mes_adelantado.configurar(app_modulo); application.register_blueprint(mes_adelantado.bp, url_prefix="/pagos")`
3. En `templates/client_debt.html`, sobre "Registrar pago": enlace "Agregar mes (adelantado o anterior)"
   a `/pagos/{{ cid }}/cliente/{{ client.id }}/agregar-mes` (respaldo antes de tocar).
4. Revisar que la generación automática de mensualidades no cree otra vez un mes que ya existe
   (debe buscar por cliente + mes de vencimiento o por la descripción).

Prueba: `python prueba_mes.py`
