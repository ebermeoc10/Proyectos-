"""Prueba con base falsa:  python prueba_mes.py"""
import os, sqlite3, tempfile, types
from flask import Flask
import mes_adelantado

ruta = os.path.join(tempfile.mkdtemp(), "c.db")
def db():
    c = sqlite3.connect(ruta); c.row_factory = sqlite3.Row; return c
with db() as c:
    c.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, company_id INT, role TEXT);
CREATE TABLE clients(id INTEGER PRIMARY KEY, company_id INT, name TEXT);
CREATE TABLE invoices(id INTEGER PRIMARY KEY, company_id INT, client_id INT, charge_id INT, description TEXT, amount_cents INT, due_date TEXT, period TEXT, created_at TEXT);
CREATE TABLE monthly_client_invoices(company_id INT, client_id INT, period TEXT, invoice_id INT, PRIMARY KEY(company_id,client_id,period));
CREATE TABLE audit(action TEXT, detail TEXT, company_id INT);
INSERT INTO users VALUES (1,1,'admin'),(2,1,'cashier');
INSERT INTO clients VALUES (159,1,'María'),(160,1,'Sin cuotas');
INSERT INTO invoices VALUES (1,1,159,NULL,'Mensualidad · noviembre 2026',2500,'2026-11-01','2026-11','x'),
                            (2,1,159,NULL,'Mensualidad · diciembre 2026',2500,'2026-12-01','2026-12','x');
INSERT INTO monthly_client_invoices VALUES (1,159,'2026-11',1),(1,159,'2026-12',2);
""")
app = Flask(__name__); app.secret_key = "x"
quien = {"id": 1}
mes_adelantado.configurar(types.SimpleNamespace(
    db=db, now=lambda: "2026-12-08T13:20:00-05:00",
    current_user=lambda: db().execute("SELECT * FROM users WHERE id=?", (quien["id"],)).fetchone() if quien["id"] else None,
    audit=lambda c, a, d="", cid=None: c.execute("INSERT INTO audit VALUES(?,?,?)", (a, str(d), cid))))
app.register_blueprint(mes_adelantado.bp, url_prefix="/pagos")
cl = app.test_client()
with cl.session_transaction() as s: s["csrf"] = "k"
U = "/pagos/1/cliente/159/agregar-mes"

t = cl.get(U).get_data(as_text=True)
assert "enero 2027" in t and "octubre 2026" in t and "25.00" in t, t
r = cl.post(U, data=dict(csrf="k", cual="siguiente")); assert r.status_code == 302 and "debt?tipo=pago" in r.headers["Location"]
r = cl.post(U, data=dict(csrf="k", cual="anterior")); assert r.status_code == 302
filas = [tuple(x) for x in db().execute("SELECT description, amount_cents, due_date FROM invoices WHERE client_id=159 ORDER BY due_date")]
print(filas)
assert filas == [("Mensualidad · octubre 2026", 2500, "2026-10-01"), ("Mensualidad · noviembre 2026", 2500, "2026-11-01"),
                 ("Mensualidad · diciembre 2026", 2500, "2026-12-01"), ("Mensualidad · enero 2027", 2500, "2027-01-01")]
# siguiente ahora propone febrero; duplicado no se permite
assert "febrero 2027" in cl.get(U).get_data(as_text=True)
with db() as c:
    try:
        mes_adelantado.agregar(c, 1, 159, "siguiente", 1); mes_adelantado.agregar(c, 1, 159, "siguiente", 1)
    except ValueError as e:
        raise AssertionError(e)
c = db()
c.execute("INSERT INTO invoices(company_id,client_id,description,amount_cents,due_date) VALUES(1,159,'Mensualidad · abril 2027',2500,'2027-03-20')")
try:
    mes_adelantado.agregar(c, 1, 159, "siguiente", 1); raise SystemExit("debió fallar")
except ValueError as e:
    assert "ya existe" in str(e)
c.rollback()
assert "no tiene mensualidades" in cl.get("/pagos/1/cliente/160/agregar-mes").get_data(as_text=True)
assert cl.post(U, data=dict(csrf="mal", cual="siguiente")).status_code == 400
quien["id"] = 2; assert cl.get(U).status_code == 403
quien["id"] = None; assert cl.get(U).status_code == 302
print("TODO OK")

# la facturación automática debe ver enero como ya generado, con su periodo bien puesto
assert db().execute("SELECT period FROM invoices WHERE description='Mensualidad · enero 2027'").fetchone()[0] == "2027-01"
assert db().execute("SELECT 1 FROM monthly_client_invoices WHERE client_id=159 AND period='2027-01'").fetchone()
print("OK facturación automática no duplica enero")
