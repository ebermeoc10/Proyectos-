"""CONTROL360 · Corregir un pago mal digitado.

Botón "Corregir" junto a "Anular" en Pagos y recibos. Permite cambiar el monto,
la forma de pago, el código del comprobante y la fecha de un abono.

Cómo lo hace (sin borrar nada):
  1. Anula el abono completo (todas las cuotas en que se repartió) y deja libre su
     código de transferencia/depósito, marcando la referencia vieja con "[corregido]".
  2. Registra el abono correcto, primero en las mismas facturas y, si sobra, en las
     siguientes pendientes del cliente (de la más antigua a la más nueva).
  3. Guarda en la auditoría cómo estaba y cómo quedó, y abre el recibo nuevo.

Solo pueden corregir el super y los administradores de la empresa (igual que Anular).

Se registra al final del WSGI:
    import corregir_pago
    corregir_pago.configurar(app_modulo)      # el módulo app de CONTROL360
    application.register_blueprint(corregir_pago.bp, url_prefix="/pagos")
"""
import json
import secrets
from contextlib import closing
from datetime import datetime

from flask import Blueprint, abort, redirect, render_template_string, request, session, url_for

bp = Blueprint("corregir_pago", __name__)
_app = {"m": None}
METODOS = ("Efectivo", "Transferencia", "Depósito", "Tarjeta", "Otro")


def configurar(app_modulo):
    _app["m"] = app_modulo


def _m():
    return _app["m"]


def _puede(u, cid):
    return bool(u) and (u["role"] == "super" or (u["role"] == "admin" and u["company_id"] == cid))


def _dinero(cents):
    return "%.2f" % ((cents or 0) / 100.0)


def _cargar(c, pid):
    p = c.execute(
        "SELECT p.*, i.client_id, cl.name AS cliente FROM payments p "
        "JOIN invoices i ON i.id=p.invoice_id AND i.company_id=p.company_id "
        "JOIN clients cl ON cl.id=i.client_id AND cl.company_id=i.company_id WHERE p.id=?", (pid,)).fetchone()
    if p is None:
        abort(404)
    ids = [pid]
    for b in c.execute("SELECT payment_ids_json FROM client_payment_batches WHERE company_id=? AND client_id=?",
                       (p["company_id"], p["client_id"])):
        try:
            lista = json.loads(b["payment_ids_json"])
        except (TypeError, ValueError):
            continue
        if pid in lista:
            ids = lista
            break
    marcas = ",".join("?" * len(ids))
    filas = c.execute(
        "SELECT p.*, i.description, i.due_date FROM payments p JOIN invoices i ON i.id=p.invoice_id "
        "WHERE p.company_id=? AND p.id IN (%s) ORDER BY p.id" % marcas, [p["company_id"]] + ids).fetchall()
    return p, filas


def _fecha_stamp(fecha_txt, stamp_viejo):
    """Mantiene la hora del pago original y cambia solo el día si se pidió."""
    fecha_txt = (fecha_txt or "").strip()
    if not fecha_txt or fecha_txt == (stamp_viejo or "")[:10]:
        return stamp_viejo
    datetime.strptime(fecha_txt, "%Y-%m-%d")  # ValueError si no es fecha válida
    resto = (stamp_viejo or "")[10:] or "T12:00:00-05:00"
    return fecha_txt + resto


def corregir(c, cid, pid, uid, monto_cents, metodo, referencia, stamp, motivo=""):
    """Hace la corrección dentro de la transacción abierta en c. Devuelve los ids nuevos."""
    from client_debts import PaymentError, invoices_for
    from payment_codes import reserve_code, validate_code
    from payment_receipts import save_snapshot
    m = _m()

    p, filas = _cargar(c, pid)
    if p["company_id"] != cid:
        abort(404)
    vigentes = [f for f in filas if f["voided_at"] is None]
    if not vigentes:
        raise PaymentError("Este pago ya está anulado; no se puede corregir.")
    if metodo not in METODOS or len(referencia) > 250:
        raise PaymentError("Revisa la forma de pago o el código del comprobante.")
    total_viejo = sum(f["amount_cents"] for f in vigentes)
    antes = dict(monto=_dinero(total_viejo), metodo=vigentes[0]["method"], referencia=vigentes[0]["reference"] or "",
                 fecha=(vigentes[0]["paid_at"] or "")[:16], pagos=[f["id"] for f in vigentes])
    if (monto_cents, metodo, referencia, stamp) == (total_viejo, antes["metodo"], antes["referencia"], vigentes[0]["paid_at"]):
        raise PaymentError("No cambiaste nada.")

    ids_viejos = [f["id"] for f in vigentes]
    marcas = ",".join("?" * len(ids_viejos))
    ahora = m.now()
    c.execute("UPDATE payments SET voided_at=?, voided_by=?, reference=TRIM(COALESCE(reference,'') || ' [corregido]') "
              "WHERE company_id=? AND id IN (%s) AND voided_at IS NULL" % marcas, [ahora, uid, cid] + ids_viejos)
    try:
        c.execute("DELETE FROM bank_operation_codes WHERE company_id=? AND payment_id IN (%s)" % marcas, [cid] + ids_viejos)
    except Exception:
        pass

    validate_code(c, cid, metodo, referencia)

    filas_cli = [dict(r) for r in invoices_for(c, cid, p["client_id"])]
    primero = []
    for f in vigentes:  # las mismas facturas primero, en su orden
        for r in filas_cli:
            if r["id"] == f["invoice_id"] and r not in primero:
                primero.append(r)
    orden = primero + [r for r in filas_cli if r not in primero]
    saldo = sum(max(0, r["amount_cents"] - r["paid"]) for r in orden)
    if monto_cents > saldo:
        raise PaymentError("El monto corregido ($%s) es mayor que lo que debe el cliente ($%s). No se cambió nada."
                           % (_dinero(monto_cents), _dinero(saldo)))

    pendiente, nuevos = monto_cents, []
    for r in orden:
        parte = min(pendiente, max(0, r["amount_cents"] - r["paid"]))
        if not parte:
            continue
        cur = c.execute("INSERT INTO payments(company_id,invoice_id,user_id,amount_cents,method,reference,paid_at) "
                        "VALUES(?,?,?,?,?,?,?)", (cid, r["id"], uid, parte, metodo, referencia, stamp))
        nuevos.append(cur.lastrowid)
        m.audit(c, "payment", cur.lastrowid, cid)
        pendiente -= parte
        if not pendiente:
            break
    assert pendiente == 0
    c.execute("INSERT INTO client_payment_batches VALUES(?,?,?,?,?,?,?,?,?)",
              (secrets.token_hex(16), cid, p["client_id"], uid, monto_cents, metodo, referencia, json.dumps(nuevos), stamp))
    reserve_code(c, cid, metodo, referencia, nuevos[0], stamp)
    save_snapshot(c, cid, p["client_id"], nuevos[0], monto_cents, metodo, referencia, stamp, orden)
    despues = dict(monto=_dinero(monto_cents), metodo=metodo, referencia=referencia, fecha=stamp[:16], pagos=nuevos)
    m.audit(c, "correct_payment", json.dumps(dict(antes=antes, despues=despues, motivo=motivo[:200]),
                                              ensure_ascii=False), cid)
    return nuevos


PAGINA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Corregir pago · CONTROL360</title>
<style>
:root{--fondo:#f4f6f9;--borde:#e3e8ee;--texto:#2b3440;--suave:#6b7685;--azul:#4a7bb7;--rojo:#c0564b;--ambar:#9a6b12}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fondo);color:var(--texto)}
header{background:#fff;border-bottom:1px solid var(--borde);padding:14px 16px;display:flex;gap:10px;align-items:center}
header a{color:var(--azul);text-decoration:none;font-size:14px}h1{font-size:18px;margin:0}
main{max-width:620px;margin:0 auto;padding:14px}.caja{background:#fff;border:1px solid var(--borde);border-radius:12px;padding:14px;margin-bottom:12px}
.fila{display:flex;justify-content:space-between;padding:4px 0;font-size:14px}.fila span:first-child{color:var(--suave)}
label{display:block;font-size:13px;color:var(--suave);margin:10px 0 4px}
input,select{width:100%;font-size:16px;padding:9px 10px;border:1px solid var(--borde);border-radius:8px;background:#fff;color:var(--texto)}
button{width:100%;margin-top:16px;font-size:16px;padding:12px;border-radius:8px;border:0;background:var(--azul);color:#fff;cursor:pointer}
.error{background:#fbeceb;color:var(--rojo);border-radius:8px;padding:10px 12px;margin-bottom:12px}
.nota{font-size:13px;color:var(--ambar);background:#fbf4e6;border-radius:8px;padding:10px 12px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}td,th{text-align:left;padding:5px 4px;border-top:1px solid var(--borde)}
</style></head><body>
<header><a href="{{ volver }}">← Pagos</a><h1>Corregir pago R-{{ '%06d'|format(p.id) }}</h1></header>
<main>
{% if error %}<div class="error">{{ error }}</div>{% endif %}
<div class="caja">
 <div class="fila"><span>Cliente</span><b>{{ p.cliente }}</b></div>
 <div class="fila"><span>Monto registrado</span><b>${{ total }}</b></div>
 <div class="fila"><span>Forma de pago</span><span>{{ viejo.method }}{% if viejo.reference %} · {{ viejo.reference }}{% endif %}</span></div>
 <div class="fila"><span>Fecha</span><span>{{ (viejo.paid_at or '')[:16]|replace('T',' ') }}</span></div>
 {% if filas|length > 1 %}<table><tr><th>Se aplicó a</th><th>Vence</th><th>Monto</th></tr>
 {% for f in filas %}<tr><td>{{ f.description }}</td><td>{{ f.due_date }}</td><td>${{ '%.2f'|format(f.amount_cents/100) }}</td></tr>{% endfor %}</table>{% endif %}
</div>
{% if anulado %}<div class="error">Este pago ya está anulado; no se puede corregir.</div>{% else %}
<form method="post" class="caja">
 <input type="hidden" name="csrf" value="{{ csrf }}">
 <label>Monto correcto ($)</label><input name="monto" inputmode="decimal" value="{{ f_monto }}" required>
 <label>Forma de pago</label><select name="metodo">{% for m in metodos %}<option {% if m == f_metodo %}selected{% endif %}>{{ m }}</option>{% endfor %}</select>
 <label>Código del comprobante (transferencia o depósito)</label><input name="referencia" value="{{ f_ref }}">
 <label>Fecha del pago</label><input type="date" name="fecha" value="{{ f_fecha }}">
 <label>Motivo (opcional)</label><input name="motivo" value="{{ f_motivo }}" placeholder="Ej.: se digitó 52 en vez de 25">
 <button>Guardar corrección</button>
 <p class="nota">El pago anterior queda anulado (no se borra) y se registra el correcto con un recibo nuevo.
 Si ya emitiste factura electrónica del SRI por este pago, esa factura no cambia.</p>
</form>{% endif %}
</main></body></html>"""


@bp.route("/<int:pid>/corregir", methods=["GET", "POST"])
def pagina(pid):
    from client_debts import PaymentError, amount_cents
    m = _m()
    u = m.current_user()
    if not u:
        return redirect("/login")
    error = None
    with closing(m.db()) as c:
        p, filas = _cargar(c, pid)
    cid = p["company_id"]
    if not _puede(u, cid):
        abort(403)
    vigentes = [f for f in filas if f["voided_at"] is None]
    viejo = vigentes[0] if vigentes else p
    total = _dinero(sum(f["amount_cents"] for f in vigentes))
    form = dict(f_monto=total, f_metodo=viejo["method"], f_ref=viejo["reference"] or "",
                f_fecha=(viejo["paid_at"] or "")[:10], f_motivo="")
    if request.method == "POST":
        form = dict(f_monto=request.form.get("monto", "").strip().replace(",", "."),
                    f_metodo=request.form.get("metodo", ""), f_ref=request.form.get("referencia", "").strip(),
                    f_fecha=request.form.get("fecha", ""), f_motivo=request.form.get("motivo", "").strip())
        try:
            monto = amount_cents(form["f_monto"])
            try:
                stamp = _fecha_stamp(form["f_fecha"], viejo["paid_at"])
            except ValueError:
                raise PaymentError("La fecha no es válida.")
            c = m.db()
            try:
                c.execute("BEGIN IMMEDIATE")
                nuevos = corregir(c, cid, pid, u["id"], monto, form["f_metodo"], form["f_ref"], stamp, form["f_motivo"])
                c.commit()
            except Exception:
                c.rollback()
                raise
            finally:
                c.close()
            return redirect(url_for("receipt", pid=nuevos[0]))
        except PaymentError as e:
            error = str(e)
    return render_template_string(PAGINA, p=p, filas=filas, viejo=viejo, total=total, error=error,
                                  anulado=not vigentes, metodos=METODOS, csrf=session.get("csrf", ""),
                                  volver=url_for("dashboard", cid=cid) + "#payments", **form)
