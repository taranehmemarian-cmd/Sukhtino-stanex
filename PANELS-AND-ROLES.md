# پنل‌ها و نقش‌های کاربری سوخت‌یار

## مدل نقش‌ها

| Persona | مقدار role در DB | شرط تکمیلی | حساب‌های فعال در DB تحویلی |
|---|---|---|---:|
| مدیر کل سامانه | `service_manager` | `is_platform_admin=1` | 1 |
| مدیر شرکت خدماتی | `service_manager` | `is_platform_admin=0` | 1 |
| مدیر جایگاه | `station_manager` | اتصال از `user_stations` | 1 |
| اپراتور جایگاه | `station_operator` | اتصال از `user_stations` | 1 |
| تعمیرکار | `technician` | `technician_id` و شرکت | 3 |

بنابراین پنج persona وجود دارد، اما فقط چهار مقدار نقش در CHECK constraint جدول `users` ثبت شده است؛ مدیر کل یک نقش مستقل نیست و با پرچم `is_platform_admin` از مدیر شرکت تفکیک می‌شود.

## پنل‌ها و صفحات

### مدیر کل سامانه (role=service_manager و is_platform_admin=1)
- مسیر: `site/admin/`
- تعداد صفحات HTML: **28**
- صفحات:
  - `companies.html`
  - `company-add.html`
  - `company-profile.html`
  - `contract-change.html`
  - `contract-saved.html`
  - `dashboard.html`
  - `downgrade.html`
  - `invoice.html`
  - `membership-requests.html`
  - `notif-history.html`
  - `notifications.html`
  - `payments.html`
  - `plans.html`
  - `renew.html`
  - `report-export.html`
  - `reports.html`
  - `role-edit.html`
  - `settings-saved.html`
  - `settings.html`
  - `station-add.html`
  - `station-edit.html`
  - `station-profile.html`
  - `stations.html`
  - `sub-requested.html`
  - `subscription.html`
  - `technician-requests.html`
  - `upgrade.html`
  - `users.html`

### مدیر شرکت خدماتی (role=service_manager و is_platform_admin=0)
- مسیر: `site/company/`
- تعداد صفحات HTML: **27**
- صفحات:
  - `assign.html`
  - `assigned.html`
  - `calendar.html`
  - `dashboard.html`
  - `maint-history.html`
  - `maintenance-add.html`
  - `maintenance-edit.html`
  - `maintenance-run.html`
  - `maintenance-saved.html`
  - `maintenance.html`
  - `mission-detail.html`
  - `missions.html`
  - `notif-history.html`
  - `notifications.html`
  - `reassign.html`
  - `reassigned.html`
  - `replacement.html`
  - `report-export.html`
  - `reports.html`
  - `settings-saved.html`
  - `settings.html`
  - `subscription.html`
  - `technician-add.html`
  - `technician-edit.html`
  - `technician-profile.html`
  - `technician-status.html`
  - `technicians.html`

### تعمیرکار (role=technician)
- مسیر: `site/technician/`
- تعداد صفحات HTML: **16**
- صفحات:
  - `completion-sent.html`
  - `dashboard.html`
  - `history.html`
  - `mission-accepted.html`
  - `mission-detail.html`
  - `mission-rejected.html`
  - `missions.html`
  - `notif-history.html`
  - `notifications.html`
  - `performance.html`
  - `progress-saved.html`
  - `progress.html`
  - `settings-saved.html`
  - `settings.html`
  - `sidebar.html`
  - `technician.html`

### اپراتور جایگاه (role=station_operator)
- مسیر: `site/operator/`
- تعداد صفحات HTML: **12**
- صفحات:
  - `account-saved.html`
  - `account.html`
  - `dashboard.html`
  - `fault-edit.html`
  - `fault-sending.html`
  - `fault-sent.html`
  - `fault-track.html`
  - `faults.html`
  - `new-fault.html`
  - `notif-history.html`
  - `notifications.html`
  - `reports.html`

### مدیر جایگاه (role=station_manager)
- مسیر: `site/panel/`
- تعداد صفحات HTML: **25**
- صفحات:
  - `assets-operators.html`
  - `calendar.html`
  - `dashboard.html`
  - `fault-approve.html`
  - `fault-detail.html`
  - `fault-done.html`
  - `fault-final.html`
  - `fault-referred.html`
  - `fault-reject.html`
  - `fault-rejected.html`
  - `faults.html`
  - `filter-empty.html`
  - `filter-results.html`
  - `filter.html`
  - `maint-history.html`
  - `maintenance.html`
  - `notif-history.html`
  - `notifications.html`
  - `report-export.html`
  - `reports.html`
  - `settings-saved.html`
  - `settings.html`
  - `station-profile.html`
  - `stations.html`
  - `subscription.html`

## صفحات عمومی

- تعداد صفحات HTML در ریشه `site/`: **17**
- نمونه صفحات: ورود، ثبت‌نام، فراموشی رمز، معرفی، تعرفه، حریم خصوصی و شرایط استفاده.

## ماتریس دسترسی در سطح API

| Persona | مشاهده اطلاعات | عملیات اصلی | محدودیت‌های بررسی‌شده |
|---|---|---|---|
| مدیر کل | داده‌های مدیریتی و کل سامانه | مدیریت شرکت، قرارداد، کاربران، اشتراک و درخواست‌ها | دسترسی مدیریتی با `is_platform_admin` |
| مدیر شرکت | داده‌های شرکت و قراردادهای فعال خودش | تخصیص مأموریت، مدیریت تعمیرکاران، سرویس و گزارش | داده‌ها بر اساس `service_company_id` و قرارداد فعال |
| مدیر جایگاه | جایگاه‌های متصل به حساب | بررسی خرابی، تأیید/رد، گزارش و نگهداری | `user_stations` |
| اپراتور | جایگاه‌های متصل و خرابی‌های همان جایگاه | ثبت و پیگیری خرابی | امکان تأیید خرابی ندارد؛ پاسخ 403 برای API مدیریتی |
| تعمیرکار | مأموریت‌های مرتبط، سوابق تخصیص و اقدامات خودش | پذیرش، اقدام تعمیراتی، ارسال نتیجه | `technician_id`، شرکت و تخصیص فعال |

توجه: این ماتریس از منطق API و دیتابیس استخراج شده است؛ همه صفحات و همه کنترل‌های بصری مرورگر به‌صورت تعاملی تست نشده‌اند.