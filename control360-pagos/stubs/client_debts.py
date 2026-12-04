# Copia simplificada de lo que hace CONTROL360 (solo para pruebas)
import re
from decimal import Decimal
class PaymentError(ValueError): pass
def amount_cents(value):
    if not re.fullmatch(r'\d{1,9}(?:\.\d{1,2})?', str(value).strip()):
        raise PaymentError('Escribe un importe válido, con un máximo de dos decimales.')
    r=int(Decimal(str(value).strip())*100)
    if r<=0: raise PaymentError('El abono debe ser mayor que cero.')
    return r
def invoices_for(c,cid,client_id):
    return c.execute('''SELECT i.*, COALESCE((SELECT SUM(p.amount_cents) FROM payments p
        WHERE p.invoice_id=i.id AND p.company_id=i.company_id AND p.voided_at IS NULL),0) AS paid
        FROM invoices i WHERE i.company_id=? AND i.client_id=? ORDER BY i.due_date, i.id''',(cid,client_id)).fetchall()
def totals(rows):
    return dict(balance=sum(max(0,r['amount_cents']-r['paid']) for r in rows))
