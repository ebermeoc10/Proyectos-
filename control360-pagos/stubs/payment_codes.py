import unicodedata
BANK_METHODS=('Transferencia','Depósito','Deposito')
def normalized_code(v): return ''.join(unicodedata.normalize('NFKC',v).split()).casefold()
def validate_code(c,cid,method,reference):
    if method not in BANK_METHODS: return
    from client_debts import PaymentError
    code=normalized_code(reference)
    if not code: raise PaymentError('Ingresa el código de la transferencia o del depósito.')
    dup=c.execute('SELECT payment_id FROM bank_operation_codes WHERE company_id=? AND code=?',(cid,code)).fetchone()
    old=c.execute("SELECT id,reference FROM payments WHERE company_id=? AND method IN ('Transferencia','Depósito','Deposito')",(cid,)).fetchall()
    pid=dup['payment_id'] if dup else next((r['id'] for r in old if normalized_code(r['reference'] or '')==code),None)
    if pid is not None: raise PaymentError('Número de comprobante ya ingresado.')
def reserve_code(c,cid,method,reference,pid,stamp):
    if method in BANK_METHODS:
        c.execute('INSERT INTO bank_operation_codes VALUES(?,?,?,?)',(cid,normalized_code(reference),pid,stamp))
