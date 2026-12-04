"""CONTROL360 · Clientes morosos por fechas (Orange.Net).

Solo LEE la base de CONTROL360: no cambia clientes, facturas ni pagos.

Muestra los clientes que tienen facturas con fecha dentro del rango elegido
(desde / hasta) y que hoy siguen sin pagarse completas, con el saldo de esas
facturas, los días de atraso y un botón de WhatsApp.

Se registra al final del WSGI, igual que el módulo de técnicos:

    import morosos
    morosos.configurar(abrir_base, 1, es_admin)   # 1 = Orange.Net
    application.register_blueprint(morosos.bp, url_prefix="/morosos")
"""
import sqlite3
from contextlib import closing
from datetime import date, datetime
from functools import wraps

from flask import Blueprint, jsonify, redirect, request, send_from_directory
import os

bp = Blueprint("morosos", __name__)
AQUI = os.path.dirname(os.path.abspath(__file__))

_cfg = {"db": None, "empresa": None, "es_admin": None, "url_login": "/login", "gracia": 2}


def configurar(db, empresa_id, es_admin, url_login="/login", dias_gracia=2):
    """db: función que abre la base de CONTROL360 (conexión sqlite3).
    empresa_id: id de la empresa (1 = Orange.Net).
    es_admin: función sin argumentos que devuelve True si el usuario actual
    puede ver la lista (super o admin de Orange)."""
    _cfg.update(db=db, empresa=empresa_id, es_admin=es_admin, url_login=url_login, gracia=dias_gracia)


def _requiere_admin(f):
    @wraps(f)
    def envoltura(*a, **kw):
        ok = False
        try:
            ok = bool(_cfg["es_admin"] and _cfg["es_admin"]())
        except Exception:
            ok = False
        if not ok:
            if request.path.endswith("/api"):
                return jsonify(error="Inicie sesión"), 401
            return redirect(_cfg["url_login"])
        return f(*a, **kw)
    return envoltura


# ------------------------------------------------------------------ columnas
# No se conoce de memoria el nombre exacto de algunas columnas; se buscan en la
# base al vuelo para no tocar nada de CONTROL360.

FECHA_FACTURA = ("due_date", "due_on", "fecha_vencimiento", "vence", "period_start",
                 "period", "billing_date", "issued_at", "issue_date", "fecha", "created_at")
ESTADO_CLIENTE = ("status", "estado", "state")
RETIRADOS = ("retirado", "retired", "inactive", "inactivo", "baja", "cancelado", "cancelled")


def _cols(c, tabla):
    return [r[1] for r in c.execute("PRAGMA table_info(%s)" % tabla)]


def _elegir(cols, candidatos):
    bajas = {x.lower(): x for x in cols}
    for k in candidatos:
        if k in bajas:
            return bajas[k]
    return None


def _a_fecha(v):
    """Convierte lo que venga en la base (texto, número unix, 'YYYY-MM') a date."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        n = float(v)
        if n > 1e11:  # milisegundos
            n /= 1000.0
        return datetime.fromtimestamp(n).date()
    s = str(v).strip()
    if s.isdigit():
        return _a_fecha(int(s))
    for texto, fmt in ((s[:10], "%Y-%m-%d"), (s[:10], "%d/%m/%Y"), (s[:7], "%Y-%m")):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _rango():
    hoy = date.today()
    try:
        desde = datetime.strptime(request.args.get("desde", ""), "%Y-%m-%d").date()
    except ValueError:
        desde = hoy.replace(day=1)
    try:
        hasta = datetime.strptime(request.args.get("hasta", ""), "%Y-%m-%d").date()
    except ValueError:
        hasta = hoy
    if hasta < desde:
        desde, hasta = hasta, desde
    return desde, hasta


def morosos(c, empresa, desde, hasta, hoy=None, gracia=2):
    hoy = hoy or date.today()
    c.row_factory = sqlite3.Row
    col_f = _elegir(_cols(c, "invoices"), FECHA_FACTURA)
    if col_f is None:
        raise RuntimeError("No se encontró la columna de fecha en las facturas.")
    ccli = _cols(c, "clients")
    col_e = _elegir(ccli, ESTADO_CLIENTE)

    filas = c.execute(
        "SELECT i.id, i.client_id, i.amount_cents, i.%s AS fecha, "
        "COALESCE((SELECT SUM(p.amount_cents) FROM payments p WHERE p.invoice_id=i.id "
        "AND p.company_id=i.company_id AND p.voided_at IS NULL), 0) AS pagado "
        "FROM invoices i WHERE i.company_id=?" % col_f, (empresa,)).fetchall()

    por_cli = {}
    for f in filas:
        fe = _a_fecha(f["fecha"])
        if fe is None or fe < desde or fe > hasta:
            continue
        debe = (f["amount_cents"] or 0) - (f["pagado"] or 0)
        if debe <= 0:
            continue
        atraso = (hoy - fe).days
        if atraso <= gracia:
            continue  # todavía dentro de los días de gracia
        d = por_cli.setdefault(f["client_id"], {"facturas": 0, "debe": 0, "atraso": 0, "desde": fe})
        d["facturas"] += 1
        d["debe"] += debe
        d["atraso"] = max(d["atraso"], atraso)
        d["desde"] = min(d["desde"], fe)

    retirados = set()
    try:  # CONTROL360 guarda "Retirado" en client_service_status (status='retired')
        retirados = {r[0] for r in c.execute(
            "SELECT client_id FROM client_service_status WHERE company_id=? AND status='retired'", (empresa,))}
    except sqlite3.Error:
        pass

    out = []
    for cid, d in por_cli.items():
        if cid in retirados:
            continue
        sel = "id, name, phone, address, document" + (", %s AS estado" % col_e if col_e else "")
        r = c.execute("SELECT %s FROM clients WHERE id=? AND company_id=?" % sel, (cid, empresa)).fetchone()
        if r is None:
            continue
        estado = (r["estado"] if col_e else "") or ""
        if str(estado).strip().lower() in RETIRADOS:
            continue
        out.append({"id": r["id"], "nombre": r["name"], "telefono": r["phone"] or "",
                    "direccion": r["address"] or "", "cedula": r["document"] or "",
                    "facturas": d["facturas"], "debe": round(d["debe"] / 100.0, 2),
                    "dias": d["atraso"], "primera": d["desde"].isoformat()})
    out.sort(key=lambda x: (-x["dias"], x["nombre"] or ""))
    return out


@bp.route("/")
@_requiere_admin
def pagina():
    return send_from_directory(AQUI, "morosos.html")


@bp.route("/api")
@_requiere_admin
def api():
    desde, hasta = _rango()
    try:
        with closing(_cfg["db"]()) as c:
            lista = morosos(c, _cfg["empresa"], desde, hasta, gracia=_cfg["gracia"])
    except (RuntimeError, sqlite3.Error) as e:
        return jsonify(error=str(e)), 500
    return jsonify(desde=desde.isoformat(), hasta=hasta.isoformat(), empresa=_cfg["empresa"],
                   clientes=lista, total=round(sum(x["debe"] for x in lista), 2))
