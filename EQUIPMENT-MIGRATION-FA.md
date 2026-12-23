# راهنمای مهاجرت بانک تجهیزات
1. برنامه را متوقف کنید و بکاپ بگیرید: `python scripts/backup_database.py`
2. برنامه را اجرا کنید؛ مهاجرت خودکار و تکرارپذیر است و داده‌ای حذف نمی‌کند.
3. بازگشت: برنامه را متوقف کنید، کد قبلی و همان بکاپ را برگردانید. داده‌های ثبت‌شده پس از بکاپ از بین می‌رود.

تغییرات: جدول‌های equipment_categories، equipment_types، asset_parts و repair_reports؛ ستون‌های جدید در station_assets؛ ستون asset_id در fault_reports، maintenance_plans و maintenance_records؛ یک trigger برای سوابق سرویس.
دیتابیس داخل ZIP ممکن است با دیتابیس عملیاتی متفاوت باشد؛ آن را جایگزین دیتابیس عملیاتی نکنید.
