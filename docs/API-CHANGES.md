# API changes in this checkpoint

All authenticated routes use `Authorization: Bearer <access_token>` unless marked public.

| Method | Route | Access | Purpose |
|---|---|---|---|
| POST | `/membership-requests` | Public | Submit a company or station membership request |
| GET | `/admin/membership-requests?status=PENDING` | Platform admin | List membership requests |
| POST | `/admin/membership-requests/{id}/review` | Platform admin | Approve or reject; rejection requires a reason |
| GET | `/admin/users` | Platform admin | List users without password/token data |
| PATCH | `/admin/users/{id}/active?is_active=true` | Platform admin | Activate/deactivate a user |
| PUT | `/auth/profile` | Authenticated user | Update own full name and username |
| GET | `/service-companies/me` | Service-company manager | Read own company's profile |
| PUT | `/service-companies/me` | Service-company manager | Update own company's name/contact/address |
| GET | `/reports/export` | Authenticated permitted roles | Export scoped fault records as CSV, XLSX, or PDF |

`/reports/export` accepts `format`, `date_from`, `date_to`, `station_id`, `workflow_status`, `priority`, and `technician_id`. All filters are applied server-side; the user's permitted company/station/technician scope is always applied independently of the supplied filters.

### فهرست جایگاه‌ها در پنل مدیر کل
صفحه `site/admin/stations.html` اکنون از `GET /stations` با توکن نشست استفاده می‌کند و فهرست جایگاه‌های فعال و اطلاعات قرارداد فعال را از API نمایش می‌دهد. جست‌وجوی متنی در سمت مرورگر انجام می‌شود؛ داده اصلی در سرور تغییر نمی‌کند.

## مرحله ۶ — اشتراک و امور مالی

- `GET /public/subscription/plans`: تعرفه‌های فعال و منتشرشده برای وب‌سایت عمومی؛ بدون نیاز به ورود.
- `GET /subscriptions/me/context`: حساب‌های متعلق به مدیر شرکت/مدیر جایگاه، اشتراک‌ها، صورتحساب‌ها و طرح‌های قابل انتخاب با اعمال محدودیت مالکیت.
- مسیرهای موجود مدیریت پلن، ایجاد/تمدید/لغو اشتراک، فهرست صورتحساب و ثبت پرداخت دستی در پنل‌های واقعی متصل شدند.
- صفحه عمومی `site/pricing.html` دیگر قیمت‌های نمونه ثابت ندارد و تعرفه‌ها را از API دریافت می‌کند.
- صفحات `site/admin/subscription.html` و `site/admin/payments.html` به API متصل شدند؛ صفحات جدید `site/company/subscription.html` و `site/panel/subscription.html` برای مشاهده و درخواست/تمدید اشتراک اضافه شدند.
- پرداخت بانکی آنلاین هنوز پیاده‌سازی نشده است. ثبت پرداخت فعلی فقط تأیید دستی مدیر کل است؛ برای درگاه واقعی باید پذیرنده/کلیدها و مستندات درگاه منتخب دریافت و callback امضاشده، استعلام تراکنش و idempotency پیاده‌سازی شود.


## گزارش‌ها، اعلان‌ها و تاریخچه (مرحله تکمیلی)

- `GET /reports/me`: گزارش یکپارچه و نقش‌محور؛ برای مدیر کل همه داده‌ها، مدیر شرکت فقط خرابی‌های شرکت خودش، مدیر/اپراتور جایگاه فقط جایگاه‌های متصل و تعمیرکار فقط مأموریت‌های تخصیص‌یافته (شامل سوابق قبلی). خروجی شامل شاخص‌های خرابی، روند ۳۰ روزه، توزیع تجهیزات، عملکرد جایگاه‌ها، عملکرد شرکت‌ها برای مدیر کل، عملکرد تعمیرکاران در نقش‌های مدیریتی و آخرین خرابی‌هاست.
- `GET /reports/export`: خروجی CSV، XLSX یا PDF با توکن Bearer و اعمال محدوده دسترسی کاربر. در فرانت‌اند دانلود با fetch و Authorization انجام می‌شود.
- `GET /notifications`: پارامترهای `unread_only`, `read_only`, `limit` (حداکثر ۲۰۰), `offset` و `notification_type`؛ خروجی شامل `unread_count`, `has_more`, `offset`, `limit` و فهرست اعلان‌هاست.
- `PATCH /notifications/{notification_id}/read` و `PATCH /notifications/read-all`: خواندن اعلان فقط در محدوده گیرنده احراز‌شده.
- `GET /faults/{fault_id}/history`: تاریخچه گردش کار، وضعیت‌های قدیمی، تخصیص‌ها، اقدامات تعمیراتی، اعلان‌های مرتبط و آرایه مرتب‌شده `timeline` را برمی‌گرداند. تعمیرکار سابق فقط سابقه مأموریت‌هایی را می‌بیند که به خودش تخصیص داشته و جزئیات تخصیص/اقدام/اعلان دیگران برای او فیلتر می‌شود.

## رابط کاربری

- گزارش‌های مدیر کل، مدیر شرکت، مدیر جایگاه و اپراتور جایگاه از API زنده `/reports/me` استفاده می‌کنند.
- خروجی Excel/PDF/CSV از طریق درخواست دارای Bearer token دریافت می‌شود.
- مرکز اعلان‌ها و تاریخچه اعلان‌ها در پنل‌های مدیر کل، شرکت، جایگاه و اپراتور به API متصل شده‌اند؛ پنل تعمیرکار نیز فهرست اعلان‌ها و تاریخچه خوانده‌شده را از API دریافت می‌کند.

## توسعه مدیریت حساب‌ها، دارایی جایگاه و OTP

- `POST /technicians/{technician_id}/reset-password` — بازنشانی رمز حساب تکنسین توسط مدیر همان شرکت؛ نسخه توکن افزایش می‌یابد و نشست‌های قبلی باطل می‌شوند.
- `GET /station-assets?station_id=...`، `POST /station-assets` و `PUT /station-assets/{asset_id}` — مشاهده، ثبت و ویرایش سکو، تجهیز، قطعه و امکانات؛ محدود به جایگاه‌های متصل به مدیر جایگاه.
- `GET /station-operators` و `POST /station-operators` — فهرست و ایجاد اپراتور برای جایگاه تحت مدیریت.
- `POST /station-operators/{user_id}/reset-password` — بازنشانی رمز اپراتور همان جایگاه.
- `POST /public/technician-signup-requests` — ثبت درخواست عمومی تکنسین با چند تخصص؛ حساب پس از تأیید مدیر سامانه ساخته می‌شود.
- `GET /admin/technician-signup-requests` و `POST /admin/technician-signup-requests/{request_id}/review` — بررسی و اتصال درخواست تکنسین به شرکت خدماتی توسط مدیر سامانه.
- `POST /auth/otp/request` و `POST /auth/otp/verify` — درخواست و اعتبارسنجی OTP شش‌رقمی با انقضای دو دقیقه و سقف تلاش.

### محدودیت OTP

برای جلوگیری از نمایش کد به کاربران واقعی، کد فقط وقتی در پاسخ API برگردانده می‌شود که `OTP_DEV_MODE=true` باشد. در محیط عملیاتی، تا زمانی که سرویس پیامک و کلیدهای دسترسی آن پیکربندی نشده‌اند، API با پیام روشن 503 پاسخ می‌دهد. اتصال به ارائه‌دهنده پیامک واقعی هنوز انجام نشده است.

## Repair completion workflow correction (2026-12-18)

- Technician repair progress now persists through `POST /faults/{fault_id}/actions` and then submits through `POST /faults/{fault_id}/submit-for-confirmation`.
- Submission now requires the active assigned technician, updates both status columns to `WAITING_CONFIRMATION`, and records a status-history event.
- Station-manager final confirmation records the actual previous status; rejection returns the operational status to `IN_PROGRESS` and records the transition.
- Station-manager UI uses `GET /faults/{fault_id}/history` and `GET /faults/{fault_id}/actions` to show the report and timeline.
- Technician list API retains the technician's own historical assignments so completed jobs remain available in personal history.
