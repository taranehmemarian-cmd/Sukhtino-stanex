"""گزارش فقط‌خواندنی پرداخت‌ها برای مدیر کل؛ هیچ وضعیتی را تغییر نمی‌دهد."""
from fastapi import Depends

def register(app, get_connection, get_current_user, admin):
    @app.get("/admin/payments")
    def payments(user: dict = Depends(get_current_user)):
        admin(user)
        c = get_connection()
        try:
            return [dict(r) for r in c.execute("""SELECT i.id AS invoice_id, i.invoice_number, i.amount, i.currency,
              i.status AS invoice_status, i.payment_method, i.payment_reference, s.account_type, s.account_id,
              s.status AS subscription_status, pa.id AS attempt_id, pa.created_at, pa.verified_at,
              CASE WHEN pa.cancelled_at IS NOT NULL AND pa.status='FAILED' THEN 'CANCELLED' ELSE pa.status END AS attempt_status
              FROM invoices i JOIN subscriptions s ON s.id=i.subscription_id
              LEFT JOIN payment_attempts pa ON pa.invoice_id=i.id
              ORDER BY i.id DESC, pa.id DESC""")]
        finally:
            c.close()
