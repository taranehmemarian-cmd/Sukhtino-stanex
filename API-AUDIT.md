# ممیزی API سوخت‌یار

نسخه: 1.1.0 | استخراج از OpenAPI زمان ممیزی: 2026-12-21

در OpenAPI تعداد **80 مسیر** و **98 عملیات HTTP** ثبت شده است. از این تعداد، 88 عملیات دارای احراز هویت Bearer و 10 عملیات عمومی هستند.

| متد | Endpoint | احراز هویت در OpenAPI | شناسه عملیات |
|---|---|---|---|
| `GET` | `/` | عمومی | `home__get` |
| `GET` | `/admin/membership-requests` | الزامی | `list_membership_requests_admin_membership_requests_get` |
| `POST` | `/admin/membership-requests/{request_id}/review` | الزامی | `review_membership_request_admin_membership_requests__request_id__review_post` |
| `GET` | `/admin/overview` | الزامی | `get_admin_overview_admin_overview_get` |
| `GET` | `/admin/technician-signup-requests` | الزامی | `list_technician_signup_requests_admin_technician_signup_requests_get` |
| `POST` | `/admin/technician-signup-requests/{request_id}/review` | الزامی | `review_technician_signup_request_admin_technician_signup_requests__request_id__review_post` |
| `GET` | `/admin/users` | الزامی | `get_platform_users_admin_users_get` |
| `PATCH` | `/admin/users/{user_id}/active` | الزامی | `set_platform_user_active_admin_users__user_id__active_patch` |
| `GET` | `/app` | عمومی | `application_home_app_get` |
| `POST` | `/auth/change-password` | الزامی | `change_own_password_auth_change_password_post` |
| `POST` | `/auth/login` | عمومی | `login_auth_login_post` |
| `GET` | `/auth/me` | الزامی | `get_my_profile_auth_me_get` |
| `POST` | `/auth/otp/request` | عمومی | `request_login_otp_auth_otp_request_post` |
| `POST` | `/auth/otp/verify` | عمومی | `verify_login_otp_auth_otp_verify_post` |
| `PUT` | `/auth/profile` | الزامی | `update_my_profile_auth_profile_put` |
| `GET` | `/faults` | الزامی | `get_faults_faults_get` |
| `POST` | `/faults` | الزامی | `create_fault_faults_post` |
| `POST` | `/faults/{fault_id}/accept` | الزامی | `accept_fault_faults__fault_id__accept_post` |
| `GET` | `/faults/{fault_id}/actions` | الزامی | `get_repair_actions_faults__fault_id__actions_get` |
| `POST` | `/faults/{fault_id}/actions` | الزامی | `create_repair_action_faults__fault_id__actions_post` |
| `POST` | `/faults/{fault_id}/approve` | الزامی | `approve_fault_faults__fault_id__approve_post` |
| `POST` | `/faults/{fault_id}/assign` | الزامی | `assign_technician_faults__fault_id__assign_post` |
| `GET` | `/faults/{fault_id}/assignments` | الزامی | `get_fault_assignments_faults__fault_id__assignments_get` |
| `POST` | `/faults/{fault_id}/cancel` | الزامی | `cancel_fault_faults__fault_id__cancel_post` |
| `POST` | `/faults/{fault_id}/confirm-completion` | الزامی | `confirm_fault_completion_faults__fault_id__confirm_completion_post` |
| `GET` | `/faults/{fault_id}/history` | الزامی | `get_fault_history_faults__fault_id__history_get` |
| `PATCH` | `/faults/{fault_id}/priority` | الزامی | `change_fault_priority_faults__fault_id__priority_patch` |
| `POST` | `/faults/{fault_id}/reject` | الزامی | `reject_fault_faults__fault_id__reject_post` |
| `POST` | `/faults/{fault_id}/reject-completion` | الزامی | `reject_fault_completion_faults__fault_id__reject_completion_post` |
| `PATCH` | `/faults/{fault_id}/status` | الزامی | `update_fault_status_faults__fault_id__status_patch` |
| `POST` | `/faults/{fault_id}/submit-for-confirmation` | الزامی | `submit_fault_for_confirmation_faults__fault_id__submit_for_confirmation_post` |
| `POST` | `/faults/{fault_id}/unable` | الزامی | `unable_fault_faults__fault_id__unable_post` |
| `GET` | `/health` | عمومی | `health_check_health_get` |
| `GET` | `/invoices` | الزامی | `list_invoices_invoices_get` |
| `PATCH` | `/invoices/{invoice_id}/mark-paid` | الزامی | `mark_invoice_paid_invoices__invoice_id__mark_paid_patch` |
| `GET` | `/maintenance/plans` | الزامی | `get_maintenance_plans_maintenance_plans_get` |
| `POST` | `/maintenance/plans` | الزامی | `create_maintenance_plan_maintenance_plans_post` |
| `GET` | `/maintenance/plans/{plan_id}` | الزامی | `get_maintenance_plan_maintenance_plans__plan_id__get` |
| `PUT` | `/maintenance/plans/{plan_id}` | الزامی | `update_maintenance_plan_maintenance_plans__plan_id__put` |
| `PATCH` | `/maintenance/plans/{plan_id}/deactivate` | الزامی | `deactivate_maintenance_plan_maintenance_plans__plan_id__deactivate_patch` |
| `GET` | `/maintenance/plans/{plan_id}/records` | الزامی | `get_maintenance_records_maintenance_plans__plan_id__records_get` |
| `POST` | `/maintenance/plans/{plan_id}/records` | الزامی | `create_maintenance_record_maintenance_plans__plan_id__records_post` |
| `GET` | `/maintenance/statistics` | الزامی | `get_maintenance_statistics_maintenance_statistics_get` |
| `GET` | `/manager-only` | الزامی | `manager_only_manager_only_get` |
| `POST` | `/membership-requests` | عمومی | `create_membership_request_membership_requests_post` |
| `GET` | `/notifications` | الزامی | `get_notifications_notifications_get` |
| `PATCH` | `/notifications/read-all` | الزامی | `mark_all_notifications_as_read_notifications_read_all_patch` |
| `PATCH` | `/notifications/{notification_id}/read` | الزامی | `mark_notification_as_read_notifications__notification_id__read_patch` |
| `GET` | `/public/stations` | عمومی | `get_public_stations_public_stations_get` |
| `GET` | `/public/subscription/plans` | عمومی | `list_public_subscription_plans_public_subscription_plans_get` |
| `POST` | `/public/technician-signup-requests` | عمومی | `public_technician_signup_public_technician_signup_requests_post` |
| `GET` | `/reports/equipment` | الزامی | `get_equipment_report_reports_equipment_get` |
| `GET` | `/reports/export` | الزامی | `export_fault_report_reports_export_get` |
| `GET` | `/reports/fault-trend` | الزامی | `get_fault_trend_reports_fault_trend_get` |
| `GET` | `/reports/me` | الزامی | `get_role_scoped_reports_reports_me_get` |
| `GET` | `/reports/stations` | الزامی | `get_stations_report_reports_stations_get` |
| `GET` | `/reports/summary` | الزامی | `get_reports_summary_reports_summary_get` |
| `GET` | `/reports/technicians` | الزامی | `get_technicians_report_reports_technicians_get` |
| `GET` | `/service-companies` | الزامی | `list_service_companies_service_companies_get` |
| `POST` | `/service-companies` | الزامی | `create_service_company_service_companies_post` |
| `GET` | `/service-companies/me` | الزامی | `get_my_service_company_service_companies_me_get` |
| `PUT` | `/service-companies/me` | الزامی | `update_my_service_company_service_companies_me_put` |
| `PUT` | `/service-companies/{company_id}` | الزامی | `update_service_company_service_companies__company_id__put` |
| `POST` | `/service-companies/{company_id}/manager` | الزامی | `create_company_manager_service_companies__company_id__manager_post` |
| `GET` | `/station-assets` | الزامی | `list_station_assets_station_assets_get` |
| `POST` | `/station-assets` | الزامی | `create_station_asset_station_assets_post` |
| `PUT` | `/station-assets/{asset_id}` | الزامی | `update_station_asset_station_assets__asset_id__put` |
| `GET` | `/station-operators` | الزامی | `list_station_operators_station_operators_get` |
| `POST` | `/station-operators` | الزامی | `create_station_operator_station_operators_post` |
| `POST` | `/station-operators/{user_id}/reset-password` | الزامی | `reset_operator_password_station_operators__user_id__reset_password_post` |
| `GET` | `/station-service-contracts` | الزامی | `list_station_service_contracts_station_service_contracts_get` |
| `POST` | `/station-service-contracts` | الزامی | `create_or_change_station_contract_station_service_contracts_post` |
| `GET` | `/stations` | الزامی | `get_stations_stations_get` |
| `POST` | `/stations` | الزامی | `create_station_stations_post` |
| `DELETE` | `/stations/{station_id}` | الزامی | `deactivate_station_stations__station_id__delete` |
| `GET` | `/stations/{station_id}` | الزامی | `get_station_stations__station_id__get` |
| `PUT` | `/stations/{station_id}` | الزامی | `update_station_stations__station_id__put` |
| `PATCH` | `/stations/{station_id}/activate` | الزامی | `activate_station_stations__station_id__activate_patch` |
| `GET` | `/subscription/plans` | الزامی | `list_subscription_plans_subscription_plans_get` |
| `POST` | `/subscription/plans` | الزامی | `create_subscription_plan_subscription_plans_post` |
| `PUT` | `/subscription/plans/{plan_id}` | الزامی | `update_subscription_plan_subscription_plans__plan_id__put` |
| `GET` | `/subscriptions` | الزامی | `list_subscriptions_subscriptions_get` |
| `POST` | `/subscriptions` | الزامی | `create_subscription_subscriptions_post` |
| `GET` | `/subscriptions/me/context` | الزامی | `get_my_subscription_context_subscriptions_me_context_get` |
| `PATCH` | `/subscriptions/{subscription_id}/cancel` | الزامی | `cancel_subscription_subscriptions__subscription_id__cancel_patch` |
| `GET` | `/subscriptions/{subscription_id}/history` | الزامی | `get_subscription_history_subscriptions__subscription_id__history_get` |
| `POST` | `/subscriptions/{subscription_id}/renew` | الزامی | `renew_subscription_subscriptions__subscription_id__renew_post` |
| `GET` | `/technicians` | الزامی | `get_technicians_technicians_get` |
| `POST` | `/technicians` | الزامی | `create_technician_technicians_post` |
| `GET` | `/technicians/{technician_id}` | الزامی | `get_technician_technicians__technician_id__get` |
| `PUT` | `/technicians/{technician_id}` | الزامی | `update_technician_technicians__technician_id__put` |
| `PATCH` | `/technicians/{technician_id}/activate` | الزامی | `activate_technician_technicians__technician_id__activate_patch` |
| `PATCH` | `/technicians/{technician_id}/deactivate` | الزامی | `deactivate_technician_technicians__technician_id__deactivate_patch` |
| `POST` | `/technicians/{technician_id}/reset-password` | الزامی | `reset_technician_password_technicians__technician_id__reset_password_post` |
| `GET` | `/users` | الزامی | `list_users_users_get` |
| `POST` | `/users` | الزامی | `create_user_users_post` |
| `PUT` | `/users/{user_id}` | الزامی | `update_user_users__user_id__put` |
| `PATCH` | `/users/{user_id}/password` | الزامی | `reset_user_password_users__user_id__password_patch` |

## نتیجه بررسی

- مستند OpenAPI از مسیر `/openapi.json` و رابط Swagger از `/docs` در تست محلی پاسخ HTTP 200 دادند.
- درخواست بدون توکن به `GET /faults` پاسخ 401 داد.
- برای هر هفت حساب فعال موجود، `/auth/me` و چند endpoint خواندنی متناسب با نقش تست شدند.
- مدیر کل به endpointهای مدیریتی دسترسی داشت؛ مدیر شرکت، مدیر جایگاه، اپراتور و تعمیرکار برای endpointهای مدیر کل پاسخ 403 گرفتند.
- تست جداسازی بین دو شرکت واقعی قابل انجام نبود؛ دیتابیس تحویلی فقط یک شرکت خدماتی فعال دارد.
- وجود مسیر در OpenAPI به معنی اثبات کامل همه ورودی‌ها، همه وضعیت‌ها و اتصال هر صفحه نیست. موارد تست‌نشده در `TEST-REPORT.md` آمده‌اند.
