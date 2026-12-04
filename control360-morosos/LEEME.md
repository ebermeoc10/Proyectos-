# CONTROL360 · Clientes morosos por fechas (Orange.Net)

Pantalla para ver los clientes morosos eligiendo **desde / hasta** (o botones rápidos:
este mes, mes pasado, hace 2 meses, últimos 3 meses, este año).

- Muestra las facturas con fecha dentro del rango que **hoy siguen sin pagarse completas**.
- Respeta los 2 días de gracia, no cuenta pagos anulados y deja fuera a los clientes "Retirado".
- Total de clientes, total adeudado, buscador, días de atraso por color y botón de WhatsApp con mensaje listo.
- **Solo lee** la base de CONTROL360: no cambia clientes, facturas ni pagos.
- La columna de fecha de las facturas se busca sola (`due_date`, `period_start`, `issued_at`, `created_at`…).

## Instalación en PythonAnywhere (pendiente)

1. Copiar `morosos.py` y `morosos.html` a `/home/Habita360/control360/morosos/`.
2. Al final de `/var/www/habita360_pythonanywhere_com_wsgi.py`, junto al bloque de técnicos:

```python
# CONTROL360: clientes morosos por fechas
import sys; sys.path.insert(0, "/home/Habita360/control360/morosos")
import morosos
morosos.configurar(ABRIR_BASE, 1, ES_ADMIN_ORANGE)   # las mismas que usa el bloque de técnicos
application.register_blueprint(morosos.bp, url_prefix="/morosos")
```

3. Entrada "Morosos por fechas" en la sección de Clientes de `templates/_c360_menu.html`
   (solo empresas cuyo nombre contiene "orange"), apuntando a `/morosos/`.
4. Pulsar **Reload** en la pestaña Web.

Para quitarlo: borrar ese bloque del WSGI y la entrada del menú, y recargar.

## Prueba

```
python prueba.py
```
