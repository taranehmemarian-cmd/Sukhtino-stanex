"""نتیجه پرداخت: وضعیت همیشه از دیتابیس خوانده می‌شود، نه از URL."""
from fastapi import Depends, HTTPException

def register(app, get_connection, get_current_user, access):
    @app.get("/invoices/{invoice_id}/result")
    def result(invoice_id: int, user: dict = Depends(get_current_user)):
        c = get_connection()
        try:
            r = c.execute("""SELECT i.id, i.invoice_number, i.amount, i.currency, i.status, i.paid_at,
                i.payment_reference, s.account_type, s.account_id, s.status AS subscription_status,
                s.start_date, s.end_date, p.name AS plan_name
                FROM invoices i JOIN subscriptions s ON s.id=i.subscription_id
                JOIN subscription_plans p ON p.id=s.plan_id WHERE i.id=?""", (invoice_id,)).fetchone()
            if not r:
                raise HTTPException(404, "صورتحساب پیدا نشد.")
            access(c, r["account_type"], r["account_id"], user)
            return dict(r)
        finally:
            c.close()
