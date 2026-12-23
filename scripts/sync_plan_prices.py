"""Align subscription plans with site/pricing.html (backs up the DB first)."""
import shutil, sqlite3, time
from pathlib import Path
db = Path(__file__).resolve().parents[1] / "sookhtyar.db"
shutil.copy2(db, db.with_name(f"sookhtyar.before-prices-{int(time.time())}.db"))
with sqlite3.connect(db) as c:
    for kind, who in (("station", "جایگاه"), ("service_company", "شرکت خدماتی")):
        for tier, label, price, limit in (("free", "پایه", 0, 1), ("pro", "حرفه‌ای", 2900000, 10), ("enterprise", "سازمانی", 9900000, 100000)):
            q = "FROM subscription_plans WHERE account_type=? AND tier_code=? AND billing_cycle='monthly'"
            if c.execute("SELECT id " + q, (kind, tier)).fetchone():
                c.execute("UPDATE subscription_plans SET price_amount=?, is_active=1 WHERE account_type=? AND tier_code=? AND billing_cycle='monthly'", (price, kind, tier))
            else:
                c.execute("INSERT INTO subscription_plans(name,account_type,billing_cycle,duration_days,price_amount,currency,description,is_active,created_at,tier_code,station_limit) "
                          "VALUES(?,?,'monthly',30,?,(SELECT currency FROM subscription_plans LIMIT 1),'',1,datetime('now'),?,?)",
                          (f"پلن {label} - {who}", kind, price, tier, limit))
print("done")
