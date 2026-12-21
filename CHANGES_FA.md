# تغییرات اشتراک و پرداخت
- استایل صفحه‌های اشتراک: site/css/my-subscription.css
- پرداخت (app/main.py): بررسی صورتحساب پیش از Verify، انقضای ۱۵ دقیقه‌ای تلاش، ثبت لغو (cancelled_at)، الزام آدرس عمومی در Production
- کد تخفیف: app/discounts.py، site/js/admin-discounts.js، جدول‌های discount_codes و discount_redemptions
- نتیجه پرداخت: app/payment_result.py و site/js/my-subscription.js
- گزارش پرداخت مدیر: app/payment_admin.py و site/js/admin-payment-log.js
- Backup/Restore: بستن اتصال‌های SQLite
## متغیرهای محیطی
ZARINPAL_SANDBOX ، ZARINPAL_MERCHANT_ID ، SOOKHTYAR_PUBLIC_BASE_URL
## بازگشت
برنامه را متوقف کنید، پوشه نسخه قبلی و پشتیبان دیتابیس را برگردانید.
