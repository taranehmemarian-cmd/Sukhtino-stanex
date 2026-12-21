# SookhtYar Development Log

## Baseline
- Git baseline commit: `95cf73c` (`checkpoint: initial-project-baseline`).
- Source archive is extracted into a separate working copy; the uploaded archive remains unchanged.
- Uploaded SQLite database is kept outside the Git repository. A byte-for-byte pre-development backup is stored separately at `SookhtYar-safety-backups/sookhtyar-predevelopment.db` in the working environment.
- The database backup SHA-256 was verified against the uploaded database.

## Completed in this development checkpoint

### Backend
- Added additive SQLite migration for `membership_requests`, its review metadata, and indexes.
- Added public `POST /membership-requests`; submitted passwords are hashed before persistence.
- Added platform-admin-only `GET /admin/membership-requests` and `POST /admin/membership-requests/{id}/review`.
- Membership approval creates either a service-company manager account or a station-manager account linked to the requested station. Rejection requires a reason.
- Redacted the stored request password hash after approval/rejection.
- Added `GET /admin/users` and `PATCH /admin/users/{id}/active`, with platform-admin authorization and protection against disabling the last active platform administrator.
- Added `PUT /auth/profile` for the current user's name and username.
- Added `GET/PUT /service-companies/me` with company-ownership enforcement and restricted editable fields.
- Added filtered, permission-scoped `GET /reports/export` for CSV and XLSX. PDF export is implemented with ReportLab plus Arabic shaping dependencies and a bundled DejaVu Sans font; the PDF path returns HTTP 503 with a clear message if the optional rendering dependencies are not installed.
- Added live membership counts to `/admin/overview`.

### Frontend
- Replaced the public registration form's fake redirect with an actual membership request submission.
- Added platform-admin membership request review page.
- Replaced static platform-admin dashboard metrics and activity placeholders with live API data.
- Replaced static admin users with live data and activate/deactivate controls.
- Replaced static report examples with real CSV/Excel/PDF export filters.
- Connected company profile, operator profile, station-manager account profile, and technician profile forms to real APIs.
- Removed the fake station-settings save form and linked to the existing station-management page instead.

### Database and operations
- The original uploaded database was not modified.
- The working test database was a disposable copy and was deleted after tests.
- Added `scripts/backup_database.py` using SQLite's online backup API and a PowerShell wrapper.
- Database files remain excluded from Git.

## Tests actually executed
- Python syntax compilation: passed for `app/*.py`.
- JavaScript syntax checks (`node --check`): passed for all JavaScript files under `site/`.
- Python HTML parser: parsed 115 HTML files without parser errors (this is not a browser rendering test).
- `git diff --check`: passed.
- API smoke/integration checks on a disposable copy of the uploaded DB: 15/15 passed. These covered health, admin overview/users/queue, platform-admin isolation, company profile access, CSV/XLSX export, membership create/approve/reject, and profile update.
- The test runner did not have `pwdlib` installed and had no network access. API tests used a process-local test shim for that dependency; this did not change production code and did not test the real Argon2 login/hash implementation.
- PDF endpoint was verified to fail closed with HTTP 503 because `arabic-reshaper` and `python-bidi` are not installed in this execution environment. They are listed in `requirements.txt`; PDF rendering still requires a Windows environment installation test.
- No full browser automation, real Windows execution, end-to-end role workflow, or payment gateway test has been completed.

## Remaining work (not complete)
- Full security audit of every API, especially assignment/reassignment, technician ownership, station ownership, and role-transition paths.
- Complete front-end/API wiring across all pages and all five roles; remaining legacy `data-go` and static screens still require page-by-page audit.
- Validate maintenance calendar behavior and due-date notification lifecycle.
- Complete membership request notification and duplicate/abuse controls.
- Expand reporting filters and verify PDF rendering on Windows with the declared dependencies.
- Finish platform-admin company/station/contract CRUD page wiring and account settings UI.
- Complete notification deduplication and all notification event coverage.
- Review subscription state transitions, invoice idempotency, and payment callback design. No real payment gateway is configured.
- Run complete browser, Windows, database migration, and role-isolation suites before declaring production readiness.

## مرحله اصلاح فهرست جایگاه‌های مدیر کل
- علت: `site/admin/stations.html` شامل سه ردیف HTML ثابت و نمونه بود و هیچ درخواست API برای بارگذاری جایگاه‌ها نداشت.
- اصلاح: صفحه به API احراز هویت‌شده `GET /stations` متصل شد؛ ردیف‌های ثابت حذف شدند و جدول اکنون کد، نام، شهر/شهرستان، نوع سوخت، شرکت دارای قرارداد فعال، تلفن و وضعیت را از پاسخ API نمایش می‌دهد.
- امکانات رابط: تعداد نتایج، جست‌وجوی محلی در فهرست، پیام وضعیت/خطا و دکمه بارگذاری مجدد.
- آزمون: با کپی موقت دیتابیس تحویلی، API در نقش مدیر پلتفرم با پاسخ HTTP 200 دقیقاً ۱۹ جایگاه برگرداند. `py_compile` و `node --check` موفق شدند. رمزنگاری/ورود واقعی و رندر مرورگر در محیط توسعه این مرحله آزموده نشدند.
- حفاظت داده: فایل دیتابیس در ZIP خروجی قرار نگرفت؛ دیتابیس ارسالی فقط به‌صورت کپی موقت برای آزمون استفاده شد.

## مرحله ۶ — اشتراک و امور مالی (توسعه تکمیلی)

- انتشار تعرفه‌های فعال در وب‌سایت عمومی از `GET /public/subscription/plans`؛ حذف تعرفه‌های نمونه ثابت از صفحه عمومی.
- اتصال مدیریت پلن‌ها و صورتحساب‌ها در پنل مدیر کل به API و دیتابیس؛ ایجاد/فعال‌سازی/غیرفعال‌سازی پلن، مشاهده اشتراک‌ها، مشاهده فاکتورها، لغو اشتراک و ثبت تأیید پرداخت دستی.
- افزودن صفحه اشتراک برای مدیر شرکت و مدیر جایگاه؛ مشاهده حساب‌های مجاز، طرح‌ها، اشتراک‌ها و فاکتورها؛ ثبت درخواست اشتراک و صدور فاکتور و تمدید.
- افزودن `tzdata` به وابستگی‌ها برای جلوگیری از خطای منطقه زمانی در نصب ویندوز.
- تست یکپارچه API روی کپی دیتابیس: نمایش تعرفه عمومی، ساخت پلن توسط مدیر کل، محدودیت حساب مدیر جایگاه، ایجاد اشتراک و فاکتور، فهرست فاکتور و فعال شدن اشتراک پس از ثبت پرداخت دستی — موفق.
- تست مرورگر واقعی و نصب ویندوز برای این مرحله هنوز توسط کاربر/محیط واقعی انجام نشده است.
- **محدودیت مهم:** درگاه پرداخت آنلاین به هیچ ارائه‌دهنده‌ای متصل نیست. ثبت پرداخت فعلی فقط دستی و توسط مدیر کل است؛ فعال‌سازی درگاه واقعی منوط به انتخاب ارائه‌دهنده و دریافت اطلاعات پذیرنده/کلیدهای امن است.


## تکمیل صفحه اصلی عمومی — نمایش تعرفه‌ها (۱۸ دسامبر ۲۰۲۶)

- بخش «تعرفه‌های رسمی سوخت‌یار» به صفحه اصلی `site/index.html` اضافه شد و از منوی اصلی نیز پیوند مستقیم به آن وجود دارد.
- نمایش تعرفه‌ها از همان endpoint عمومی `GET /public/subscription/plans` انجام می‌شود؛ پلن‌های غیرفعال/منتشرنشده نمایش داده نمی‌شوند و هیچ قیمت نمونه‌ای hardcode نشده است.
- اسکریپت مشترک `site/js/pricing.js` برای صفحه اصلی و صفحه مستقل تعرفه‌ها استفاده می‌شود؛ ظاهر کارت‌ها بر اساس محل نمایش (صفحه اصلی تیره یا صفحه تعرفه‌ها) تنظیم می‌شود.
- لینک مشاهده جزئیات کامل تعرفه‌ها و تماس برای مشاوره در بخش جدید قرار گرفت.
- کنترل‌ها: `node --check` برای اسکریپت‌های صفحه، تجزیه HTML با `HTMLParser`، `python -m py_compile app/*.py` و `git diff --check` موفق.
- تست مرورگر واقعی و اجرای محیط ویندوز در این مرحله انجام نشده است.

## مرحله تکمیلی گزارش‌ها، اعلان‌ها و تاریخچه (الف، ب، ج)

### گزارش‌ها و آمار
- API جدید `GET /reports/me` با محدوده دسترسی نقش جاری اضافه شد: مدیر کل، مدیر شرکت، مدیر/اپراتور جایگاه و تعمیرکار.
- آمار بر اساس `workflow_status` محاسبه می‌شود و شامل کل، در انتظار رسیدگی، فعال، تکمیل‌شده، ردشده، فوری و ریسک ایمنی است.
- روند ۳۰ روزه، نوع تجهیزات، عملکرد جایگاه‌ها، عملکرد تعمیرکاران و برای مدیر کل عملکرد شرکت‌های خدماتی برگردانده می‌شود.
- صفحات گزارش مدیر کل، شرکت، جایگاه و اپراتور به API زنده متصل شدند؛ صفحه گزارش اپراتور نیز اضافه شد.
- خروجی CSV و Excel با احراز هویت Bearer تست شد. رابط کاربری دانلود را با درخواست احرازشده انجام می‌دهد؛ دانلود مستقیم بدون توکن اصلاح شد.

### اعلان‌ها
- فهرست اعلان‌ها دارای صفحه‌بندی `limit/offset` و فیلتر `unread_only`, `read_only`, `notification_type` شد.
- API شمارش اعلان‌های خوانده‌نشده، وضعیت صفحه بعد و محدودیت حداکثر ۲۰۰ رکورد را برمی‌گرداند.
- اعلان‌های عملیاتی و اشتراک برای مدیران کل فعال نیز ثبت می‌شوند؛ گیرندگان عادی همچنان بر اساس شرکت، جایگاه و مأموریت محدود می‌مانند.
- مرکز اعلان‌ها و تاریخچه خوانده‌شده در پنل مدیر کل، مدیر شرکت، مدیر جایگاه و اپراتور به API وصل شدند. پنل تعمیرکار نیز تاریخچه خوانده‌شده را نمایش می‌دهد.

### سوابق و تاریخچه
- `GET /faults/{fault_id}/history` اکنون علاوه بر تغییر وضعیت و گردش کار، تخصیص‌ها، اقدامات تعمیراتی، اعلان‌های مرتبط و `timeline` مرتب‌شده را برمی‌گرداند.
- تعمیرکار می‌تواند سابقه مأموریت‌های قبلی خودش را حتی پس از پایان تخصیص ببیند؛ جزئیات تخصیص و اقدامات سایر تعمیرکاران برای او فیلتر می‌شود.

### تست‌ها و محدودیت‌ها
- `python -m py_compile app/*.py`: موفق.
- `node --check` برای فایل‌های JavaScript: موفق.
- HTMLParser برای ۱۱۹ صفحه HTML: موفق.
- `git diff --check`: موفق.
- تست API روی کپی دیتابیس آزمایشی: گزارش نقش‌محور برای هفت حساب نمونه، تفکیک ۲۹ خرابی مدیر کل/شرکت در برابر ۱۰ خرابی مدیر/اپراتور جایگاه، فیلتر اعلان خوانده‌شده/نشده، تاریخچه مأموریت قبلی تعمیرکار، خروجی CSV و XLSX و گیرندگان مدیر کل: موفق.
- دیتابیس اصلی تغییر نکرد؛ تست‌ها روی کپی موقت انجام و فایل آزمایشی پس از تست حذف شد.
- PDF به دلیل نبود بسته‌های `arabic-reshaper` و `python-bidi` در محیط اجرای آزمایش این مرحله اجرا نشد؛ این بسته‌ها در `requirements.txt` هستند و باید هنگام نصب پروژه نصب شوند.
- تست مرورگر واقعی و نصب/اجرای نهایی روی Windows هنوز انجام نشده است.

## مرحله توسعه: مدیریت رمز، دارایی جایگاه، اپراتورها و OTP

- اضافه شدن بازنشانی رمز تکنسین توسط مدیر شرکت با محدودیت مالکیت شرکت و ابطال نشست‌های قبلی.
- اضافه شدن ثبت و مشاهده سکوها، تجهیزات، قطعات و امکانات جایگاه برای مدیر همان جایگاه.
- اضافه شدن ایجاد اپراتور و بازنشانی رمز او توسط مدیر همان جایگاه.
- اضافه شدن انتخاب چند تخصص برای تکنسین در فرم ایجاد/ویرایش شرکت و درخواست ثبت‌نام عمومی تکنسین؛ درخواست عمومی پس از تأیید مدیر سامانه و اتصال به شرکت خدماتی به حساب تبدیل می‌شود.
- اضافه شدن صفحه مدیر سامانه برای بررسی درخواست‌های ثبت‌نام تکنسین.
- اتصال فرم OTP به API درخواست و اعتبارسنجی کد؛ حالت توسعه با `OTP_DEV_MODE=true` کد آزمایشی برمی‌گرداند.
- اتصال پیامک واقعی هنوز نیازمند انتخاب و تنظیم سرویس‌دهنده پیامک است؛ در حالت عادی API صریحاً 503 می‌دهد و ادعای ارسال پیامک ندارد.
- دیتابیس اصلی کاربر در این مرحله باز نشده است؛ مهاجرت‌ها افزایشی و در startup اجرا می‌شوند.

## A18 ـ Idempotency and notification deduplication (2026-12-19)
- Added persisted idempotency keys for fault creation and repair-action creation.
- Added unique notification event keys and wired event keys into selected workflow/subscription/maintenance notifications.
- Updated main fault and technician repair forms to reuse keys across retries of the same payload.
- Unit tests passed for response replay, payload conflict (409), duplicate notification suppression, Python compile, and JavaScript syntax.
- Full FastAPI end-to-end test remains pending because pwdlib and a test database are unavailable in this environment.
