"""Prueba con base falsa:  python prueba.py   (usa stubs/ en lugar de los módulos reales)"""
import os, sys, sqlite3, tempfile, types, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs"))
from flask import Flask, session
import corregir_pago

ruta = os.path.join(tempfile.mkdtemp(), "c.db")
def db():
    c = sqlite3.connect(ruta); c.row_factory = sqlite3.Row; return c
with db() as c:
    c.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, company_id INT, role TEXT);
CREATE TABLE clients(id INTEGER PRIMARY KEY, company_id INT, name TEXT);
CREATE TABLE invoices(id INTEGER PRIMARY KEY, company_id INT, client_id INT, description TEXT, amount_cents INT, due_date TEXT);
CREATE TABLE payments(id INTEGER PRIMARY KEY, company_id INT, invoice_id INT, user_id INT, amount_cents INT, method TEXT, reference TEXT, paid_at TEXT, voided_at TEXT, voided_by INT);
CREATE TABLE client_payment_batches(token TEXT PRIMARY KEY, company_id INT, client_id INT, user_id INT, amount_cents INT, method TEXT, reference TEXT, payment_ids_json TEXT, created_at TEXT);
CREATE TABLE bank_operation_codes(company_id INT, code TEXT, payment_id INT, created_at TEXT);
CREATE TABLE payment_receipt_snapshots(payment_id INTEGER PRIMARY KEY, company_id INT, client_id INT, data TEXT);
CREATE TABLE audit(action TEXT, detail TEXT, company_id INT);
INSERT INTO users VALUES (1,1,'admin'),(2,1,'cashier'),(3,2,'admin');
INSERT INTO clients VALUES (10,1,'Ana Pérez');
INSERT INTO invoices VALUES (100,1,10,'Internet oct',2500,'2026-10-14'),(101,1,10,'Internet nov',2500,'2026-11-14'),(102,1,10,'Internet dic',2500,'2026-12-14');
-- abono de 50 repartido en oct y nov, con transferencia ABC123 (se quería 25)
INSERT INTO payments VALUES (1,1,100,1,2500,'Transferencia','ABC123','2026-12-02T09:15:00-05:00',NULL,NULL),
                            (2,1,101,1,2500,'Transferencia','ABC123','2026-12-02T09:15:00-05:00',NULL,NULL);
INSERT INTO client_payment_batches VALUES ('t1',1,10,1,5000,'Transferencia','ABC123','[1, 2]','2026-12-02');
INSERT INTO bank_operation_codes VALUES (1,'abc123',1,'2026-12-02');
""")

app = Flask(__name__); app.secret_key = "x"
quien = {"id": 1}
m = types.SimpleNamespace(
    db=db, now=lambda: "2026-12-04T10:40:00-05:00",
    current_user=lambda: (db().execute("SELECT * FROM users WHERE id=?", (quien["id"],)).fetchone() if quien["id"] else None),
    audit=lambda c, a, d="", cid=None: c.execute("INSERT INTO audit VALUES(?,?,?)", (a, str(d), cid)))
corregir_pago.configurar(m)
app.register_blueprint(corregir_pago.bp, url_prefix="/pagos")
app.add_url_rule("/receipt/<int:pid>", "receipt", lambda pid: "recibo %d" % pid)
app.add_url_rule("/company/<int:cid>", "dashboard", lambda cid: "dash")
cl = app.test_client()
with cl.session_transaction() as s: s["csrf"] = "k"

r = cl.get("/pagos/2/corregir"); assert r.status_code == 200 and "Ana Pérez" in r.get_data(as_text=True), r.status_code
assert "50.00" in r.get_data(as_text=True)

# misma transferencia, monto correcto 25: debe dejar oct pagado y nov pendiente
r = cl.post("/pagos/2/corregir", data=dict(csrf="k", monto="25", metodo="Transferencia", referencia="ABC123", fecha="2026-12-02", motivo="se digitó 50"))
assert r.status_code == 302 and "/receipt/3" in r.headers["Location"], (r.status_code, r.get_data(as_text=True)[:500])
c = db()
vig = c.execute("SELECT invoice_id, amount_cents, reference, paid_at FROM payments WHERE voided_at IS NULL").fetchall()
print("vigentes:", [tuple(x) for x in vig])
assert [tuple(x)[:3] for x in vig] == [(100, 2500, "ABC123")] and vig[0]["paid_at"].startswith("2026-12-02T09:15")
anul = c.execute("SELECT reference FROM payments WHERE voided_at IS NOT NULL").fetchall()
assert all(x[0] == "ABC123 [corregido]" for x in anul)
assert c.execute("SELECT payment_id FROM bank_operation_codes").fetchall()[0][0] == 3
print("auditoría:", c.execute("SELECT detail FROM audit WHERE action='correct_payment'").fetchone()[0])

# cambiar fecha y a efectivo
r = cl.post("/pagos/3/corregir", data=dict(csrf="k", monto="25", metodo="Efectivo", referencia="", fecha="2026-12-01"))
assert r.status_code == 302
v = db().execute("SELECT method, paid_at FROM payments WHERE voided_at IS NULL").fetchone()
assert v["method"] == "Efectivo" and v["paid_at"] == "2026-12-01T09:15:00-05:00", tuple(v)
assert db().execute("SELECT COUNT(*) FROM bank_operation_codes").fetchone()[0] == 0

# monto mayor que la deuda -> error y nada cambia
antes = db().execute("SELECT COUNT(*) FROM payments").fetchone()[0]
r = cl.post("/pagos/4/corregir", data=dict(csrf="k", monto="100", metodo="Efectivo", referencia="", fecha="2026-12-01"))
t = r.get_data(as_text=True); assert r.status_code == 200 and "mayor que lo que debe" in t
assert db().execute("SELECT COUNT(*) FROM payments").fetchone()[0] == antes
assert db().execute("SELECT voided_at FROM payments WHERE id=4").fetchone()[0] is None   # rollback ok

# nada cambiado
r = cl.post("/pagos/4/corregir", data=dict(csrf="k", monto="25", metodo="Efectivo", referencia="", fecha="2026-12-01"))
assert "No cambiaste nada" in r.get_data(as_text=True)
# pago anulado
assert "ya está anulado" in cl.get("/pagos/1/corregir").get_data(as_text=True)
# monto mayor que antes pero dentro de deuda: 75 -> cubre oct, nov, dic
r = cl.post("/pagos/4/corregir", data=dict(csrf="k", monto="75", metodo="Efectivo", referencia="", fecha="2026-12-01"))
assert r.status_code == 302
print("después de 75:", [tuple(x) for x in db().execute("SELECT invoice_id, amount_cents FROM payments WHERE voided_at IS NULL")])
# permisos
quien["id"] = 2; assert cl.get("/pagos/5/corregir").status_code == 403
quien["id"] = 3; assert cl.get("/pagos/5/corregir").status_code == 403
quien["id"] = None; assert cl.get("/pagos/5/corregir").status_code == 302
print("TODO OK")
