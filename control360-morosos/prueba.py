"""Prueba con una base falsa parecida a CONTROL360:  python prueba.py"""
import sqlite3, os, tempfile
from datetime import date
from flask import Flask
import morosos

ruta = os.path.join(tempfile.mkdtemp(), "c360.db")
c = sqlite3.connect(ruta)
c.executescript("""
CREATE TABLE clients (id INTEGER PRIMARY KEY, company_id INT, name TEXT, phone TEXT, address TEXT, document TEXT, status TEXT);
CREATE TABLE invoices (id INTEGER PRIMARY KEY, company_id INT, client_id INT, amount_cents INT, due_date TEXT);
CREATE TABLE client_service_status (company_id INT, client_id INT, status TEXT);
INSERT INTO client_service_status VALUES (1,2,'active');
CREATE TABLE payments (id INTEGER PRIMARY KEY, company_id INT, invoice_id INT, amount_cents INT, voided_at TEXT);
INSERT INTO clients VALUES (1,1,'Ana Pérez','0991111111','','0701','Activo'),
 (2,1,'Luis Mora','0992222222','','0702','Activo'),
 (3,1,'Retirado Uno','0993333333','','0703','Retirado'),
 (4,2,'Otra Empresa','0994444444','','0704','Activo'),
 (5,1,'Retirado Dos','0995','','0705','');
INSERT INTO client_service_status VALUES (1,5,'retired');
INSERT INTO invoices VALUES (1,1,1,2000,'2026-11-14'),(2,1,1,2000,'2026-10-14'),
 (3,1,2,2500,'2026-11-05'),(4,1,3,2000,'2026-11-10'),(5,1,4,3000,'2026-11-10'),(6,1,2,2500,'2026-12-03'),(7,1,5,2000,'2026-11-02');
INSERT INTO payments VALUES (1,1,2,2000,NULL),(2,1,3,1000,NULL),(3,1,3,1500,'2026-11-06');
""")
c.commit(); c.close()

def abrir():
    return sqlite3.connect(ruta)

hoy = date(2026, 12, 4)
with abrir() as cx:
    nov = morosos.morosos(cx, 1, date(2026,11,1), date(2026,11,30), hoy=hoy)
    print("noviembre:", [(x["nombre"], x["debe"], x["dias"]) for x in nov])
    assert [x["nombre"] for x in nov] == ["Luis Mora", "Ana Pérez"]   # 29 días, 20 días
    assert nov[0]["debe"] == 15.0 and nov[1]["debe"] == 20.0            # pago anulado no cuenta
    oct_ = morosos.morosos(cx, 1, date(2026,10,1), date(2026,10,31), hoy=hoy)
    assert oct_ == [], oct_                                              # octubre pagado
    dic = morosos.morosos(cx, 1, date(2026,12,1), date(2026,12,31), hoy=hoy)
    assert dic == [], dic                                                # dentro de gracia

app = Flask(__name__); app.secret_key = "x"
morosos.configurar(abrir, 1, lambda: True)
app.register_blueprint(morosos.bp, url_prefix="/morosos")
cl = app.test_client()
r = cl.get("/morosos/api?desde=2026-11-01&hasta=2026-11-30"); print(r.status_code, r.get_json()["total"])
assert r.status_code == 200
assert cl.get("/morosos/").status_code == 200
morosos.configurar(abrir, 1, lambda: False)
assert cl.get("/morosos/api").status_code == 401
assert cl.get("/morosos/").status_code == 302
print("TODO OK")
