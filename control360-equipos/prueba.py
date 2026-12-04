"""Prueba con bases falsas:  python prueba.py"""
import os, sqlite3, tempfile, types, time
from flask import Flask
import equipos

d = tempfile.mkdtemp(); RC = os.path.join(d, "c.db"); RT = os.path.join(d, "t.db")
def db():
    c = sqlite3.connect(RC); c.row_factory = sqlite3.Row; return c
with db() as c:
    c.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, company_id INT, role TEXT, name TEXT);
CREATE TABLE clients(id INTEGER PRIMARY KEY, company_id INT, name TEXT, phone TEXT, address TEXT, document TEXT, house_location TEXT);
CREATE TABLE client_service_status(client_id INTEGER PRIMARY KEY, company_id INT, status TEXT, updated_at TEXT);
CREATE TABLE audit(action TEXT, detail TEXT, company_id INT);
INSERT INTO users VALUES (1,1,'cashier','Secretaria'),(2,2,'admin','Otro');
INSERT INTO clients VALUES (10,1,'Ana','0991','Calle 1','01','-3.2581000, -79.9554000'),(11,1,'Luis','0992','Calle 2','02',NULL),(12,1,'Activo','0993','','03',NULL);
INSERT INTO client_service_status VALUES (10,1,'retired','2026-12-01T10:00:00'),(11,1,'retired','2026-11-20T10:00:00'),(12,1,'active','2026-11-01');
""")
with sqlite3.connect(RT) as t:
    t.executescript("""CREATE TABLE tecnicos(id INTEGER PRIMARY KEY, nombre TEXT, activo INT);
INSERT INTO tecnicos VALUES (1,'Pedro',1);
CREATE TABLE ordenes(id INTEGER PRIMARY KEY AUTOINCREMENT, tecnico_id INT, tipo TEXT, cliente TEXT, telefono TEXT, direccion TEXT,
 notas TEXT, lat REAL, lng REAL, fecha TEXT, estado TEXT DEFAULT 'pendiente', creada INT, terminada INT, nota_tecnico TEXT DEFAULT '', cliente_id INT);""")
quien = {"id": 1}
m = types.SimpleNamespace(db=db,
    current_user=lambda: (db().execute("SELECT * FROM users WHERE id=?", (quien["id"],)).fetchone() if quien["id"] else None),
    audit=lambda c, a, det="", cid=None: c.execute("INSERT INTO audit VALUES(?,?,?)", (a, str(det), cid)))
equipos.configurar(m, 1, RT)
app = Flask(__name__); app.secret_key = "x"; app.register_blueprint(equipos.bp, url_prefix="/equipos")
cl = app.test_client()
with cl.session_transaction() as s: s["csrf"] = "k"

h = cl.get("/equipos/").get_data(as_text=True)
assert "Por retirar (2)" in h and "Ana" in h and "Luis" in h and "Activo" not in h and "Pedro" in h
# orden al técnico
r = cl.post("/equipos/10/orden", data=dict(csrf="k", tecnico_id="1", notas="llevar escalera")); assert r.status_code == 302
o = sqlite3.connect(RT).execute("SELECT tipo, cliente, tecnico_id, lat, cliente_id, notas FROM ordenes").fetchone(); print("orden:", o)
assert o[0] == "Retiro de equipos" and o[2] == 1 and abs(o[3] + 3.2581) < 1e-6 and o[4] == 10
assert "Orden enviada al técnico" in cl.get("/equipos/").get_data(as_text=True)
# el técnico termina la orden -> se marca solo
with sqlite3.connect(RT) as t: t.execute("UPDATE ordenes SET estado='terminada', terminada=?, nota_tecnico='ONU y router'", (int(time.time()),))
h = cl.get("/equipos/").get_data(as_text=True); assert "Por retirar (1)" in h and "Ana" not in h
h = cl.get("/equipos/?ver=retirados").get_data(as_text=True); assert "Ana" in h and "Técnico (app)" in h
# marcar manual
r = cl.post("/equipos/11/retirado", data=dict(csrf="k", equipos=["ONU", "Router"], nota="lo trajo el cliente")); assert r.status_code == 302
assert "Por retirar (0)" in cl.get("/equipos/").get_data(as_text=True)
h = cl.get("/equipos/?ver=retirados").get_data(as_text=True); assert "ONU, Router" in h and "Secretaria" in h
# deshacer
cl.post("/equipos/11/deshacer", data=dict(csrf="k")); assert "Por retirar (1)" in cl.get("/equipos/").get_data(as_text=True)
# cliente no retirado -> 404 ; otra empresa -> 403 ; sin sesión -> login
assert cl.post("/equipos/12/retirado", data=dict(csrf="k")).status_code == 404
quien["id"] = 2; assert cl.get("/equipos/").status_code == 403
quien["id"] = None; assert cl.get("/equipos/").status_code == 302
print("TODO OK")
