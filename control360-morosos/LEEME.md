# CONTROL360 · Clientes morosos por fechas (Orange.Net)

Pantalla para ver los clientes morosos eligiendo **desde / hasta** (o botones rápidos:
este mes, mes pasado, hace 2 meses, últimos 3 meses, este año).

- Muestra las facturas con fecha dentro del rango que **hoy siguen sin pagarse completas**.
- Respeta los 2 días de gracia, no cuenta pagos anulados y deja fuera a los clientes "Retirado".
- Total de clientes, total adeudado, buscador, días de atraso por color y botón de WhatsApp con mensaje listo.
- **Solo lee** la base de CONTROL360: no cambia clientes, facturas ni pagos.
- La columna de fecha de las facturas se busca sola (`due_date`, `period_start`, `issued_at`, `created_at`…).

## Instalado en PythonAnywhere (4-dic-2026)

- Archivos en `/home/Habita360/control360/morosos/` (`morosos.py`, `morosos.html`).
- Bloque "CONTROL360 · Morosos por fechas" en `/var/www/habita360_pythonanywhere_com_wsgi.py`,
  justo después del de técnicos (respaldo: `morosos/wsgi_respaldo_morosos.py`).
- Menú: "Morosos por fechas" debajo de "Morosos" en `templates/_c360_menu.html`
  (solo admins de Orange; respaldo: `_c360_menu_respaldo_morosos.html`).
- Usa `invoices.due_date` (vencimiento) y excluye `client_service_status = 'retired'`.
- Pantalla: https://habita360.pythonanywhere.com/morosos/

Para quitarlo: devolver el WSGI y el menú a sus respaldos y pulsar **Reload**.

## Prueba

```
python prueba.py
```
