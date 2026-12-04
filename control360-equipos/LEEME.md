# CONTROL360 · Equipos por retirar (Orange.Net)

Menú Clientes → **Equipos por retirar**: clientes con estado "Retirado" a los que falta recoger el equipo.

- **Mandar al técnico**: crea una orden "Retiro de equipos" en Técnicos en campo (con dirección, teléfono
  y ubicación de la casa). Cuando el técnico la termina en la app, el equipo queda como retirado solo.
- **Ya se retiró**: marcar a mano qué se recogió (ONU, router, fuente, antena, otro) y una nota.
- Pestaña **Ya retirados** con fecha y quién lo marcó; botón **Deshacer**.
- No cambia el estado del cliente ni los cobros. Si el cliente se reactiva, sale de la lista.
- Datos en la tabla nueva `equipment_pickups` de la base de CONTROL360.
- Entran super, admin y cajero de Orange.

## Instalado en PythonAnywhere (4-dic-2026)

- `/home/Habita360/control360/equipos/equipos.py`
- Bloque "CONTROL360 · Equipos por retirar" en el WSGI (respaldo: `equipos/wsgi_respaldo_equipos.py`).
- Menú: "Equipos por retirar" debajo de "Lista para cortes" (respaldo: `_c360_menu_respaldo_equipos.html`).

## Prueba

```
python prueba.py
```
