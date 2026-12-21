# راهنمای نصب، پیکربندی، Backup و Restore سوخت‌یار

## ۱. پیش‌نیازها

- Python نسخه سازگار با FastAPI و وابستگی‌های `requirements.txt`.
- دسترسی نوشتن محدود به مسیر دیتابیس SQLite و پوشه Backup.
- HTTPS و reverse proxy مناسب برای استقرار عمومی.
- نصب کامل وابستگی‌ها، به‌خصوص `pwdlib[argon2]`, `arabic-reshaper` و `python-bidi`.

## ۲. نصب

در ریشه پروژه:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

در Linux/macOS:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## ۳. پیکربندی اسرار

کلید تصادفی بسازید:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

آن را به‌عنوان secret محیطی تنظیم کنید:

```powershell
$env:SOOKHTYAR_SECRET_KEY = "کلید-تصادفی-تولیدشده"
$env:OTP_DEV_MODE = "false"
```

در Linux/macOS:

```bash
export SOOKHTYAR_SECRET_KEY='کلید-تصادفی-تولیدشده'
export OTP_DEV_MODE=false
```

کلید باید حداقل ۳۲ بایت باشد و نباید placeholder یا مقدار ثابت نمونه باشد. کلید را در Git، فایل عمومی یا log قرار ندهید. تغییر کلید JWT توکن‌های قبلی را نامعتبر می‌کند.

## ۴. دیتابیس

فایل `sookhtyar.db` را در ریشه پروژه (کنار پوشه `app`) قرار دهید. مسیر پیش‌فرض در `app/database.py` همین مسیر است.

پیش از اولین اجرای نسخه‌ای که migration دارد، Backup بگیرید. برنامه هنگام startup مهاجرت‌های افزایشی را اجرا می‌کند. اگر تخصیص‌های فعال تکراری برای یک تعمیرکار پیدا شود، migration برای جلوگیری از تغییر خودکار سوابق متوقف می‌شود؛ تعارض را دستی و با ثبت دلیل حل کنید.

## ۵. اجرا

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

در محیط توسعه می‌توان `--reload` افزود. در تولید از process manager و reverse proxy با HTTPS استفاده کنید.

- سلامت: `GET /health`
- Swagger: `/docs`
- OpenAPI: `/openapi.json`
- سایت: `/site/index.html`

## ۶. Backup

اسکریپت از SQLite Online Backup API استفاده می‌کند:

```bash
python scripts/backup_database.py --source sookhtyar.db --destination backups/database
```

خروجی پس از ساخت با `PRAGMA integrity_check` بررسی می‌شود. پوشه Backup باید دسترسی محدود، رمزگذاری و سیاست نگهداری مشخص داشته باشد. Backup را در همان دیسک/سرور تنها نسخه نگه ندارید.

## ۷. Restore

**پیش از بازیابی، برنامه را متوقف کنید.** اسکریپت فایل Backup را از نظر integrity و foreign key بررسی می‌کند. اگر دیتابیس مقصد وجود داشته باشد، بدون پرچم تأیید آن را جایگزین نمی‌کند و پیش از جایگزینی از مقصد Backup می‌گیرد.

```bash
python scripts/restore_database.py   --backup backups/database/sookhtyar-YYYYMMDD-HHMMSS.db   --target sookhtyar.db   --backup-dir backups/database   --confirm-replace
```

پس از Restore:

1. خروجی integrity_check باید `ok` باشد.
2. `PRAGMA foreign_key_check` باید بدون ردیف باشد.
3. `/health` را بررسی کنید.
4. ورود، داشبورد و گردش‌های عملیاتی را در staging تست کنید.

## ۸. OTP و پرداخت

- `OTP_DEV_MODE` فقط برای توسعه است. در تولید باید false باشد.
- در نسخه ممیزی‌شده ارائه‌دهنده پیامک متصل نیست؛ برای فعال‌سازی OTP باید سرویس و کلیدهای واقعی افزوده شوند.
- پرداخت آنلاین به درگاه بانکی متصل نیست؛ ثبت پرداخت دستی به معنی تأیید تراکنش درگاه نیست.

## ۹. پیش از بهره‌برداری

موارد `REMAINING-TASKS.md` و `SECURITY-REPORT.md` باید بسته شوند. تست مرورگر، تست چندشرکتی، Rate Limit، Audit Log جامع و PDF فارسی از موارد مهم باقیمانده‌اند.
