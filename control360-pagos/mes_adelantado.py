"""CONTROL360 · Agregar un mes a la deuda del cliente (pago adelantado o mes anterior).

En la pantalla de deuda del cliente (Registrar pago) aparece el enlace
"Agregar mes". Abre una página con dos botones:

  * Mes siguiente  -> crea la cuota del mes que sigue a la última (ej.: enero 2027),
                      para cobrar meses por adelantado.
  * Mes anterior   -> crea la cuota del mes antes de la primera (ej.: octubre 2026),
                      para cuando el cliente paga un mes que el sistema no generó.

La cuota nueva es copia de la última mensualidad del cliente (mismo valor y mismo
día de vencimiento), con su descripción "Mensualidad · enero 2027". Luego aparece en
"¿Qué meses paga?" y se registra el pago normal, con un solo código de transferencia.

No deja crear un mes que ya existe. Solo super y admin de la empresa. Queda en la auditoría.

Se registra al final del WSGI, igual que corregir_pago:
    import mes_adelantado
    mes_adelantado.configurar(app_modulo)
    application.register_blueprint(mes_adelantado.bp, url_prefix="/pagos")
"""
import calendar
from contextlib import closing
from datetime import date

from flask import Blueprint, abort, redirect, render_template_string, request, session

bp = Blueprint("mes_adelantado", __name__)
_app = {"m": None}
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")
# columnas de periodo que algunas versiones guardan además del vencimiento
PERIODO = ("period", "period_start", "periodo", "billing_month", "month")


def configurar(app_modulo):
    _app["m"] = app_modulo


def _m():
    return _app["m"]


def _puede(u, cid):
    return bool(u) and (u["role"] == "super" or (u["role"] == "admin" and u["company_id"] == cid))


def _fecha(txt):
    y, mo, d = (int(x) for x in str(txt)[:10].split("-"))
    return date(y, mo, d)


def _mover(f, meses, dia):
    n = f.year * 12 + (f.month - 1) + meses
    y, mo = divmod(n, 12)
    mo += 1
    return date(y, mo, min(dia, calendar.monthrange(y, mo)[1]))


def _desc(f):
    return "Mensualidad · %s %d" % (MESES[f.month - 1], f.year)


def _mensualidades(c, cid, client_id):
    return [dict(r) for r in c.execute(
        "SELECT * FROM invoices WHERE company_id=? AND client_id=? AND description LIKE 'Mensualidad%' "
        "ORDER BY due_date, id", (cid, client_id))]


def propuesta(c, cid, client_id, cual):
    """Devuelve (fila_base, fecha_nueva) para 'siguiente' o 'anterior', o None si el cliente no tiene cuotas."""
    filas = _mensualidades(c, cid, client_id)
    if not filas:
        return None
    base = filas[-1]  # el valor y el día salen de la última mensualidad
    dia = _fecha(base["due_date"]).day
    ref = _fecha(filas[-1]["due_date"]) if cual == "siguiente" else _fecha(filas[0]["due_date"])
    return base, _mover(ref, 1 if cual == "siguiente" else -1, dia)


def agregar(c, cid, client_id, cual, uid):
    """Crea la cuota dentro de la transacción abierta en c. Devuelve (id, descripción)."""
    p = propuesta(c, cid, client_id, cual)
    if p is None:
        raise ValueError("Este cliente no tiene mensualidades para copiar.")
    base, nueva = p
    desc = _desc(nueva)
    mes = nueva.strftime("%Y-%m")
    for f in c.execute("SELECT description, due_date FROM invoices WHERE company_id=? AND client_id=?", (cid, client_id)):
        if (f["description"] or "").strip().lower() == desc.lower() or \
                ((f["description"] or "").startswith("Mensualidad") and str(f["due_date"])[:7] == mes):
            raise ValueError("La cuota de %s %d ya existe." % (MESES[nueva.month - 1], nueva.year))
    hay_mci = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='monthly_client_invoices'").fetchone()
    if hay_mci and c.execute("SELECT 1 FROM monthly_client_invoices WHERE company_id=? AND client_id=? AND period=?",
                             (cid, client_id, mes)).fetchone():
        raise ValueError("La cuota de %s %d ya existe." % (MESES[nueva.month - 1], nueva.year))
    fila = {k: v for k, v in base.items() if k != "id"}
    fila["description"] = desc
    fila["due_date"] = nueva.isoformat()
    if "charge_id" in fila:
        fila["charge_id"] = None  # no queda atada al cargo de la cuota copiada
    for k in PERIODO:  # si existe una columna de periodo, se ajusta con el mismo formato
        if k in fila and fila[k]:
            v = str(fila[k])
            fila[k] = nueva.replace(day=1).isoformat()[:len(v)] if len(v) in (7, 10) else fila[k]
    for k in ("created_at", "issued_at"):
        if k in fila:
            fila[k] = _m().now()
    cols = list(fila)
    cur = c.execute("INSERT INTO invoices(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))),
                    [fila[k] for k in cols])
    if hay_mci:
        # la facturación automática del día 1 salta este mes: así no cobra dos veces
        c.execute("INSERT INTO monthly_client_invoices(company_id,client_id,period,invoice_id) VALUES(?,?,?,?)",
                  (cid, client_id, mes, cur.lastrowid))
    _m().audit(c, "add_month_invoice", "%s (cliente %s)" % (desc, client_id), cid)
    return cur.lastrowid, desc


PAGINA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Agregar mes · CONTROL360</title>
<style>
:root{--fondo:#f4f6f9;--borde:#e3e8ee;--texto:#2b3440;--suave:#6b7685;--azul:#4a7bb7;--rojo:#c0564b}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fondo);color:var(--texto)}
header{background:#fff;border-bottom:1px solid var(--borde);padding:14px 16px;display:flex;gap:10px;align-items:center}
header a{color:var(--azul);text-decoration:none;font-size:14px}h1{font-size:18px;margin:0}
main{max-width:560px;margin:0 auto;padding:14px}.caja{background:#fff;border:1px solid var(--borde);border-radius:12px;padding:14px;margin-bottom:12px}
p{font-size:14px;color:var(--suave)}button{width:100%;font-size:16px;padding:12px;border-radius:8px;border:0;background:var(--azul);color:#fff;cursor:pointer}
button.sec{background:#fff;color:var(--azul);border:1px solid var(--azul)}.error{background:#fbeceb;color:var(--rojo);border-radius:8px;padding:10px 12px;margin-bottom:12px}
</style></head><body>
<header><a href="{{ volver }}">← Volver</a><h1>Agregar mes · {{ cliente }}</h1></header>
<main>
{% if error %}<div class="error">{{ error }}</div>{% endif %}
{% if sig %}
<form method="post" class="caja"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="cual" value="siguiente">
 <p>Pago adelantado: se crea la cuota de <b>{{ sig.mes }}</b> por <b>${{ sig.valor }}</b>, vence {{ sig.vence }}.</p>
 <button>Agregar {{ sig.mes }}</button></form>
<form method="post" class="caja"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="cual" value="anterior">
 <p>Mes que el sistema no generó: se crea la cuota de <b>{{ ant.mes }}</b> por <b>${{ ant.valor }}</b>, vence {{ ant.vence }}.</p>
 <button class="sec">Agregar {{ ant.mes }}</button></form>
<p>Después marca los meses en "¿Qué meses paga?" y registra el pago completo con un solo código.</p>
{% else %}<div class="error">Este cliente no tiene mensualidades para copiar.</div>{% endif %}
</main></body></html>"""


def _info(c, cid, client_id, cual):
    p = propuesta(c, cid, client_id, cual)
    if not p:
        return None
    base, f = p
    return dict(mes="%s %d" % (MESES[f.month - 1], f.year), valor="%.2f" % (base["amount_cents"] / 100.0),
                vence=f.isoformat())


@bp.route("/<int:cid>/cliente/<int:client_id>/agregar-mes", methods=["GET", "POST"])
def pagina(cid, client_id):
    m = _m()
    u = m.current_user()
    if not u:
        return redirect("/login")
    if not _puede(u, cid):
        abort(403)
    volver = "/company/%d/clients/%d/debt?tipo=pago" % (cid, client_id)
    error = None
    with closing(m.db()) as c:
        cli = c.execute("SELECT name FROM clients WHERE id=? AND company_id=?", (client_id, cid)).fetchone()
    if cli is None:
        abort(404)
    if request.method == "POST":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        c = m.db()
        try:
            c.execute("BEGIN IMMEDIATE")
            agregar(c, cid, client_id, request.form.get("cual"), u["id"])
            c.commit()
            return redirect(volver)
        except ValueError as e:
            c.rollback()
            error = str(e)
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
    with closing(m.db()) as c:
        sig, ant = _info(c, cid, client_id, "siguiente"), _info(c, cid, client_id, "anterior")
    return render_template_string(PAGINA, cliente=cli["name"], sig=sig, ant=ant, error=error,
                                  csrf=session.get("csrf", ""), volver=volver)
