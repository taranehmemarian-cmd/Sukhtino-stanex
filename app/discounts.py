"""کد تخفیف؛ محاسبه و اعتبارسنجی فقط در سرور."""
import secrets
from datetime import date
from typing import Optional
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS discount_codes(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL,
      kind TEXT NOT NULL CHECK(kind IN ('percent','fixed')), value INTEGER NOT NULL, plan_id INTEGER,
      account_type TEXT, account_id TEXT, starts_on TEXT, ends_on TEXT, max_uses INTEGER NOT NULL DEFAULT 1,
      is_active INTEGER NOT NULL DEFAULT 1, created_by INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS discount_redemptions(id INTEGER PRIMARY KEY, code_id INTEGER NOT NULL,
      invoice_id INTEGER NOT NULL UNIQUE, user_id INTEGER, original INTEGER, discount INTEGER, final INTEGER,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

def quote(c, code, plan, account_type, account_id):
    ensure(c)
    r = c.execute("SELECT * FROM discount_codes WHERE code=?", (code.strip().upper(),)).fetchone()
    def bad(msg): raise HTTPException(status_code=400, detail=msg)
    if not r or not r["is_active"]: bad("کد تخفیف نامعتبر است.")
    today = date.today().isoformat()
    if r["starts_on"] and today < r["starts_on"]: bad("زمان استفاده از این کد هنوز نرسیده است.")
    if r["ends_on"] and today > r["ends_on"]: bad("کد تخفیف منقضی شده است.")
    if r["plan_id"] and r["plan_id"] != plan["id"]: bad("این کد برای این طرح نیست.")
    if r["account_id"] and (r["account_type"], r["account_id"]) != (account_type, str(account_id)): bad("این کد برای این حساب نیست.")
    used = c.execute("""SELECT COUNT(*) FROM discount_redemptions d JOIN invoices i ON i.id=d.invoice_id
                        WHERE d.code_id=? AND i.status<>'CANCELLED'""", (r["id"],)).fetchone()[0]
    if used >= r["max_uses"]: bad("سقف استفاده از این کد پر شده است.")
    original = int(plan["price_amount"])
    off = original * r["value"] // 100 if r["kind"] == "percent" else r["value"]
    final = original - off
    if final < (1000 if plan["currency"] == "IRT" else 10000): bad("مبلغ نهایی کمتر از حداقل پرداخت آنلاین است.")
    return {"code_id": r["id"], "original": original, "discount": off, "final": final, "currency": plan["currency"]}

def apply(c, code, plan, account_type, account_id, invoice_id, user_id):
    q = quote(c, code, plan, account_type, account_id)
    c.execute("UPDATE invoices SET amount=? WHERE id=? AND status='UNPAID'", (q["final"], invoice_id))
    c.execute("INSERT INTO discount_redemptions(code_id,invoice_id,user_id,original,discount,final) VALUES(?,?,?,?,?,?)",
              (q["code_id"], invoice_id, user_id, q["original"], q["discount"], q["final"]))

class Quote(BaseModel):
    account_type: str
    account_id: str
    plan_id: int
    code: str

class NewCode(BaseModel):
    kind: str = Field(pattern="^(percent|fixed)$")
    value: int = Field(gt=0)
    plan_id: Optional[int] = None
    account_type: Optional[str] = None
    account_id: Optional[str] = None
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    max_uses: int = Field(1, gt=0)

def register(app, get_connection, get_current_user, access, admin):
    def run(fn):
        c = get_connection()
        try:
            ensure(c); out = fn(c); c.commit(); return out
        finally:
            c.close()

    @app.post("/subscriptions/quote")
    def preview(d: Quote, user: dict = Depends(get_current_user)):
        def f(c):
            access(c, d.account_type, d.account_id, user)
            plan = c.execute("SELECT * FROM subscription_plans WHERE id=? AND is_active=1", (d.plan_id,)).fetchone()
            if not plan: raise HTTPException(404, "طرح پیدا نشد.")
            return quote(c, d.code, plan, d.account_type, d.account_id)
        return run(f)

    @app.post("/admin/discount-codes", status_code=201)
    def create(d: NewCode, user: dict = Depends(get_current_user)):
        admin(user)
        if d.kind == "percent" and d.value >= 100: raise HTTPException(422, "درصد باید کمتر از ۱۰۰ باشد.")
        if bool(d.account_id) != bool(d.account_type): raise HTTPException(422, "نوع و شناسه حساب را با هم وارد کنید.")
        code = secrets.token_hex(6).upper()
        row = d.model_dump(mode="json") | {"code": code, "created_by": user["id"]}
        run(lambda c: c.execute(f"INSERT INTO discount_codes({','.join(row)}) VALUES({','.join('?'*len(row))})", tuple(row.values())))
        return {"code": code}

    @app.get("/admin/discount-codes")
    def listing(user: dict = Depends(get_current_user)):
        admin(user)
        return run(lambda c: [dict(r) for r in c.execute("""SELECT d.*,(SELECT COUNT(*) FROM discount_redemptions x
            WHERE x.code_id=d.id) AS uses FROM discount_codes d ORDER BY id DESC""")])

    @app.patch("/admin/discount-codes/{code_id}/toggle")
    def toggle(code_id: int, user: dict = Depends(get_current_user)):
        admin(user)
        run(lambda c: c.execute("UPDATE discount_codes SET is_active=1-is_active WHERE id=?", (code_id,)))
        return {"ok": True}

def register_history(app, get_connection, get_current_user, admin):
    @app.get("/admin/discount-codes/{code_id}/redemptions")
    def history(code_id: int, user: dict = Depends(get_current_user)):
        admin(user)
        c = get_connection()
        try:
            ensure(c)
            return [dict(r) for r in c.execute("""SELECT x.created_at, x.user_id, x.original, x.discount, x.final,
                i.invoice_number, i.status FROM discount_redemptions x JOIN invoices i ON i.id=x.invoice_id
                WHERE x.code_id=? ORDER BY x.id DESC""", (code_id,))]
        finally:
            c.close()
