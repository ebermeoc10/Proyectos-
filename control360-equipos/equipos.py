"""CONTROL360 · Equipos por retirar (Orange.Net).

Lista de clientes con estado "Retirado" a los que todavía hay que recoger el equipo
(ONU, router, etc.). Desde la lista se puede:
  - Mandar al técnico: crea una orden "Retiro de equipos" en Técnicos en campo.
    Cuando el técnico la termina en la app, el equipo queda marcado como retirado solo.
  - Marcar "Ya se retiró" a mano (qué se recogió y una nota).
  - Deshacer, si se marcó por error.

No toca el estado del cliente ni sus cobros. Si el cliente se reactiva, sale de la lista.

Se registra al final del WSGI:
    import equipos
    equipos.configurar(app_modulo, 1)          # 1 = Orange.Net
    application.register_blueprint(equipos.bp, url_prefix="/equipos")
"""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, redirect, render_template_string, request, session, url_for

bp = Blueprint("equipos", __name__)
_cfg = {"m": None, "empresa": 1, "tec_db": None}
EQUIPOS = ("ONU", "Router", "Fuente / cargador", "Antena", "Otro")
TZ = timezone(timedelta(hours=-5))

ESQUEMA = """CREATE TABLE IF NOT EXISTS equipment_pickups(
  company_id INTEGER NOT NULL, client_id INTEGER NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente', orden_id INTEGER, orden_creada TEXT,
  equipos TEXT DEFAULT '', nota TEXT DEFAULT '', retirado_at TEXT, retirado_por TEXT,
  PRIMARY KEY(company_id, client_id))"""


def configurar(app_modulo, empresa_id=1, tecnicos_db=None):
    _cfg.update(m=app_modulo, empresa=empresa_id,
                tec_db=tecnicos_db or os.environ.get("TECNICOS_DB",
                                                    "/home/Habita360/control360/tecnicos_orange/tecnicos.db"))


def _ahora():
    return datetime.now(TZ).isoformat(timespec="seconds")


def _usuario():
    m = _cfg["m"]
    u = m.current_user()
    if not u:
        return None
    if u["role"] == "super" or (u["role"] in ("admin", "cashier") and u["company_id"] == _cfg["empresa"]):
        return u
    abort(403)


def _tec():
    p = _cfg["tec_db"]
    if not p or not os.path.exists(p):
        return None
    c = sqlite3.connect(p, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _sincronizar_ordenes(c):
    """Si el técnico terminó la orden de retiro, marca el equipo como retirado."""
    pend = c.execute("SELECT client_id, orden_id FROM equipment_pickups WHERE company_id=? AND estado='pendiente' "
                     "AND orden_id IS NOT NULL", (_cfg["empresa"],)).fetchall()
    if not pend:
        return
    t = _tec()
    if t is None:
        return
    with closing(t):
        for p in pend:
            o = t.execute("SELECT estado, terminada, nota_tecnico FROM ordenes WHERE id=?", (p["orden_id"],)).fetchone()
            if o is None:
                c.execute("UPDATE equipment_pickups SET orden_id=NULL, orden_creada=NULL WHERE company_id=? AND client_id=?",
                          (_cfg["empresa"], p["client_id"]))
            elif o["estado"] == "terminada":
                cuando = datetime.fromtimestamp(o["terminada"], TZ).isoformat(timespec="seconds") if o["terminada"] else _ahora()
                c.execute("UPDATE equipment_pickups SET estado='retirado', retirado_at=?, retirado_por='Técnico (app)', "
                          "nota=? WHERE company_id=? AND client_id=?",
                          (cuando, (o["nota_tecnico"] or "")[:300], _cfg["empresa"], p["client_id"]))


def listar(c, ver="pendientes"):
    c.row_factory = sqlite3.Row
    c.execute(ESQUEMA)
    _sincronizar_ordenes(c)
    cols = {r[1] for r in c.execute("PRAGMA table_info(clients)")}
    ubic = "cl.house_location" if "house_location" in cols else "NULL"
    filas = c.execute(
        "SELECT cl.id, cl.name, cl.phone, cl.address, cl.document, %s AS ubicacion, s.updated_at AS retirado_desde, "
        "e.estado, e.orden_id, e.orden_creada, e.equipos, e.nota, e.retirado_at, e.retirado_por "
        "FROM client_service_status s JOIN clients cl ON cl.id=s.client_id AND cl.company_id=s.company_id "
        "LEFT JOIN equipment_pickups e ON e.client_id=cl.id AND e.company_id=cl.company_id "
        "WHERE s.company_id=? AND s.status='retired' ORDER BY s.updated_at DESC, cl.name" % ubic,
        (_cfg["empresa"],)).fetchall()
    filas = [dict(f) for f in filas]
    for f in filas:
        f["estado"] = f["estado"] or "pendiente"
    if ver == "retirados":
        return [f for f in filas if f["estado"] == "retirado"]
    return [f for f in filas if f["estado"] != "retirado"]


def _asegurar(c, cid):
    c.execute(ESQUEMA)
    ok = c.execute("SELECT 1 FROM client_service_status s JOIN clients cl ON cl.id=s.client_id "
                   "WHERE s.company_id=? AND s.client_id=? AND s.status='retired'", (_cfg["empresa"], cid)).fetchone()
    if not ok:
        abort(404)
    c.execute("INSERT OR IGNORE INTO equipment_pickups(company_id, client_id) VALUES(?,?)", (_cfg["empresa"], cid))


def _latlng(txt):
    try:
        a, b = [float(x) for x in str(txt or "").split(",")]
        return a, b
    except (TypeError, ValueError):
        return None, None


PAGINA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Equipos por retirar · CONTROL360</title>
<style>
:root{--fondo:#f4f6f9;--borde:#e3e8ee;--texto:#2b3440;--suave:#6b7685;--azul:#4a7bb7;--verde:#3f9d6b;--ambar:#c9952e}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fondo);color:var(--texto)}
header{background:#fff;border-bottom:1px solid var(--borde);padding:14px 16px;display:flex;gap:10px;align-items:center}
header a{color:var(--azul);text-decoration:none;font-size:14px}h1{font-size:18px;margin:0;flex:1}
main{max-width:900px;margin:0 auto;padding:14px}
.tabs{display:flex;gap:8px;margin-bottom:12px}.tabs a{padding:8px 14px;border-radius:20px;border:1px solid var(--borde);background:#fff;color:var(--texto);text-decoration:none;font-size:14px}
.tabs a.on{background:var(--azul);border-color:var(--azul);color:#fff}
.ok{background:#e9f6ef;color:#2c7a52;border-radius:8px;padding:10px 12px;margin-bottom:12px}
.cli{background:#fff;border:1px solid var(--borde);border-radius:12px;padding:12px 14px;margin-bottom:10px}
.top{display:flex;gap:10px;align-items:flex-start}.top .info{flex:1;min-width:0}.nom{font-weight:600}
.det{font-size:13px;color:var(--suave);margin-top:2px}
.chip{font-size:12px;padding:2px 8px;border-radius:10px;color:#fff;display:inline-block;margin-top:4px}
.acc{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button,.btn{font-size:14px;padding:8px 12px;border-radius:8px;border:1px solid var(--borde);background:#fff;color:var(--texto);cursor:pointer;text-decoration:none}
button.prim{background:var(--azul);border-color:var(--azul);color:#fff}button.verde{background:var(--verde);border-color:var(--verde);color:#fff}
details{margin-top:8px}summary{cursor:pointer;color:var(--azul);font-size:14px}
.f{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px;font-size:14px}
.f label{display:flex;gap:4px;align-items:center}input[type=text],select{font-size:15px;padding:7px 9px;border:1px solid var(--borde);border-radius:8px;min-width:0}
.vacio{text-align:center;color:var(--suave);padding:30px 10px}
</style></head><body>
<header><a href="/">← Inicio</a><h1>Equipos por retirar</h1></header>
<main>
<div class="tabs"><a href="?ver=pendientes" class="{{ 'on' if ver=='pendientes' }}">Por retirar ({{ n_pend }})</a>
<a href="?ver=retirados" class="{{ 'on' if ver=='retirados' }}">Ya retirados</a></div>
{% if msg %}<div class="ok">{{ msg }}</div>{% endif %}
{% for f in filas %}<div class="cli">
 <div class="top"><div class="info"><div class="nom">{{ f.name }}</div>
  <div class="det">{{ f.address or 'sin dirección' }}{% if f.phone %} · {{ f.phone }}{% endif %}</div>
  <div class="det">Retirado desde {{ (f.retirado_desde or '')[:10] }}</div>
  {% if f.estado == 'retirado' %}<span class="chip" style="background:var(--verde)">Equipo retirado {{ (f.retirado_at or '')[:10] }}</span>
   <div class="det">{{ f.equipos }}{% if f.nota %} · {{ f.nota }}{% endif %}{% if f.retirado_por %} · {{ f.retirado_por }}{% endif %}</div>
  {% elif f.orden_id %}<span class="chip" style="background:var(--azul)">Orden enviada al técnico {{ (f.orden_creada or '')[:10] }}</span>
  {% else %}<span class="chip" style="background:var(--ambar)">Pendiente</span>{% endif %}
 </div>
 {% if f.ubicacion %}<a class="btn" target="_blank" href="https://www.google.com/maps?q={{ f.ubicacion|replace(' ','') }}">Mapa</a>{% endif %}
 </div>
 {% if f.estado == 'retirado' %}
  <form method="post" action="{{ url_for('equipos.deshacer', cid=f.id) }}" class="acc"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Deshacer</button></form>
 {% else %}
  {% if not f.orden_id and tecnicos is not none %}<details><summary>Mandar al técnico</summary>
   <form method="post" action="{{ url_for('equipos.orden', cid=f.id) }}" class="f"><input type="hidden" name="csrf" value="{{ csrf }}">
   <select name="tecnico_id"><option value="">Sin asignar</option>{% for t in tecnicos %}<option value="{{ t.id }}">{{ t.nombre }}</option>{% endfor %}</select>
   <input type="text" name="notas" placeholder="Nota para el técnico (opcional)">
   <button class="prim">Crear orden de retiro</button></form></details>{% endif %}
  <details><summary>Ya se retiró</summary>
   <form method="post" action="{{ url_for('equipos.retirado', cid=f.id) }}" class="f"><input type="hidden" name="csrf" value="{{ csrf }}">
   {% for e in equipos %}<label><input type="checkbox" name="equipos" value="{{ e }}" {{ 'checked' if e in ('ONU',) }}> {{ e }}</label>{% endfor %}
   <input type="text" name="nota" placeholder="Nota (opcional)">
   <button class="verde">Guardar</button></form></details>
 {% endif %}
</div>{% else %}<div class="vacio">{{ 'No hay equipos pendientes de retirar 🎉' if ver=='pendientes' else 'Todavía no hay equipos marcados como retirados.' }}</div>{% endfor %}
</main></body></html>"""


@bp.route("/")
def lista():
    u = _usuario()
    if not u:
        return redirect("/login")
    ver = "retirados" if request.args.get("ver") == "retirados" else "pendientes"
    m = _cfg["m"]
    with closing(m.db()) as c:
        filas = listar(c, ver)
        n_pend = len(filas) if ver == "pendientes" else len(listar(c, "pendientes"))
        c.commit()
    tecnicos = None
    t = _tec()
    if t is not None:
        with closing(t):
            try:
                tecnicos = [dict(r) for r in t.execute("SELECT id, nombre FROM tecnicos WHERE activo=1 ORDER BY nombre")]
            except sqlite3.Error:
                tecnicos = None
    return render_template_string(PAGINA, filas=filas, ver=ver, n_pend=n_pend, tecnicos=tecnicos, equipos=EQUIPOS,
                                  csrf=session.get("csrf", ""), msg=request.args.get("msg", ""))


@bp.route("/<int:cid>/orden", methods=["POST"])
def orden(cid):
    u = _usuario()
    if not u:
        return redirect("/login")
    m = _cfg["m"]
    t = _tec()
    if t is None:
        abort(503)
    with closing(m.db()) as c, closing(t):
        _asegurar(c, cid)
        cl = c.execute("SELECT * FROM clients WHERE id=? AND company_id=?", (cid, _cfg["empresa"])).fetchone()
        ya = c.execute("SELECT orden_id FROM equipment_pickups WHERE company_id=? AND client_id=?",
                       (_cfg["empresa"], cid)).fetchone()
        if not ya["orden_id"]:
            lat, lng = _latlng(cl["house_location"] if "house_location" in cl.keys() else None)
            tec_id = request.form.get("tecnico_id") or None
            notas = ("Retirar equipo (cliente retirado). " + request.form.get("notas", "").strip())[:500]
            cols = {r[1] for r in t.execute("PRAGMA table_info(ordenes)")}
            campos = ["tecnico_id", "tipo", "cliente", "telefono", "direccion", "notas", "lat", "lng", "fecha", "creada"]
            valores = [int(tec_id) if tec_id else None, "Retiro de equipos", cl["name"], cl["phone"] or "",
                       cl["address"] or "", notas, lat, lng, datetime.now(TZ).date().isoformat(),
                       int(datetime.now(TZ).timestamp())]
            if "cliente_id" in cols:
                campos.append("cliente_id")
                valores.append(cid)
            cur = t.execute("INSERT INTO ordenes (%s) VALUES (%s)" % (",".join(campos), ",".join("?" * len(campos))),
                            valores)
            t.commit()
            c.execute("UPDATE equipment_pickups SET orden_id=?, orden_creada=? WHERE company_id=? AND client_id=?",
                      (cur.lastrowid, _ahora(), _cfg["empresa"], cid))
            m.audit(c, "equipo_orden_retiro", "%s:orden %s" % (cid, cur.lastrowid), _cfg["empresa"])
        c.commit()
    return redirect(url_for("equipos.lista", msg="Orden de retiro creada para %s." % cl["name"]))


@bp.route("/<int:cid>/retirado", methods=["POST"])
def retirado(cid):
    u = _usuario()
    if not u:
        return redirect("/login")
    m = _cfg["m"]
    eq = ", ".join(e for e in request.form.getlist("equipos") if e in EQUIPOS)
    with closing(m.db()) as c:
        _asegurar(c, cid)
        c.execute("UPDATE equipment_pickups SET estado='retirado', equipos=?, nota=?, retirado_at=?, retirado_por=? "
                  "WHERE company_id=? AND client_id=?",
                  (eq, request.form.get("nota", "").strip()[:300], _ahora(), u["name"], _cfg["empresa"], cid))
        m.audit(c, "equipo_retirado", "%s:%s" % (cid, eq), _cfg["empresa"])
        c.commit()
    return redirect(url_for("equipos.lista", msg="Equipo marcado como retirado."))


@bp.route("/<int:cid>/deshacer", methods=["POST"])
def deshacer(cid):
    u = _usuario()
    if not u:
        return redirect("/login")
    m = _cfg["m"]
    with closing(m.db()) as c:
        _asegurar(c, cid)
        c.execute("UPDATE equipment_pickups SET estado='pendiente', retirado_at=NULL, retirado_por=NULL, "
                  "orden_id=NULL, orden_creada=NULL WHERE company_id=? AND client_id=?", (_cfg["empresa"], cid))
        m.audit(c, "equipo_retirado_deshacer", str(cid), _cfg["empresa"])
        c.commit()
    return redirect(url_for("equipos.lista", ver="retirados", msg="Se volvió a poner como pendiente."))
