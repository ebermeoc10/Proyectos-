import json
def save_snapshot(c,cid,client_id,pid,amount,method,reference,stamp,rows):
    from client_debts import totals
    before=totals(rows)['balance']
    c.execute('INSERT INTO payment_receipt_snapshots VALUES(?,?,?,?)',(pid,cid,client_id,json.dumps(dict(amount=amount,before=before))))
