// اتصال ورود سایت عمومی و پنل‌ها به API پروژه (همان توکن و کلید برنامهٔ اصلی)
(() => {
  const TOKEN_KEY = 'sookhtyar_access_token';   // همان کلید static/script.js
  const USER_KEY = 'sookhtyar_user';
  const BASE = '/site/';
  const cfg = document.currentScript.dataset;
  const token = () => sessionStorage.getItem(TOKEN_KEY);
  const clear = () => { sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(USER_KEY); };

  // نوع پنل هر کاربر؛ مدیر پلتفرم از service_manager با is_platform_admin جداست
  const kind = (u) => (u.role === 'station_manager' ? 'station_manager'
    : u.role === 'station_operator' ? 'station_operator'
    : u.role === 'technician' ? 'technician'
    : (u.role === 'service_manager' && u.is_platform_admin) ? 'platform_admin'
    : u.role === 'service_manager' ? 'service_manager' : null);
  const PANEL = {
    station_manager: BASE + 'panel/dashboard.html',
    station_operator: BASE + 'operator/dashboard.html',
    platform_admin: BASE + 'admin/dashboard.html',
    technician: BASE + 'technician/dashboard.html',
    service_manager: BASE + 'company/dashboard.html',
  };
  const home = (u) => PANEL[kind(u)] || '/';

  async function me() {
    const t = token();
    if (!t) return null;
    try {
      const r = await fetch('/auth/me', { headers: { Authorization: 'Bearer ' + t } });
      if (!r.ok) return null;
      const d = await r.json();
      const u = d.user || d;
      sessionStorage.setItem(USER_KEY, JSON.stringify(u));
      return u;
    } catch { return null; }
  }

  document.querySelectorAll('[data-logout]').forEach((a) =>
    a.addEventListener('click', (e) => { e.preventDefault(); clear(); location.replace(cfg.home || '/site/index.html'); }));

  // صفحه‌های پنل: فقط نوع کاربرِ مجاز (پیش‌فرض: مدیر جایگاه)
  if ('guard' in cfg) {
    const need = cfg.guard || 'station_manager';
    me().then((u) => {
      if (!u) { clear(); location.replace(cfg.login); return; }
      if (kind(u) !== need) { location.replace(home(u)); return; }
      const n = document.getElementById('meName');
      if (n) n.textContent = u.full_name || u.username;
      document.body.hidden = false;
    });
  }

  // صفحهٔ ورود
  const form = document.getElementById('loginForm');
  if (form) {
    const msg = document.getElementById('loginMsg');
    // صفحه ورود باید حتی با وجود نشست قبلی نمایش داده شود؛ هدایت فقط پس از ورود موفق انجام می‌شود.
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      msg.textContent = '';
      const btn = form.querySelector('button[type=submit]');
      btn.disabled = true;
      try {
        const r = await fetch('/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username: form.elements.user.value.trim(), password: form.elements.pass.value }),
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'نام کاربری یا رمز عبور صحیح نیست.');
        sessionStorage.setItem(TOKEN_KEY, d.access_token);
        const u = (await me()) || d.user;   // /auth/me شامل is_platform_admin هم هست
        location.replace(home(u));
      } catch (err) {
        msg.textContent = err.message || 'ورود ناموفق بود.';
      } finally { btn.disabled = false; }
    });
  }


  // ورود پیامکی واقعی؛ ارسال فقط وقتی درگاه پیامک پیکربندی شده یا OTP_DEV_MODE فعال باشد.
  const smsForm = document.getElementById('formLoginSms');
  if (smsForm) {
    const phone = document.getElementById('smsPhone');
    const code = document.getElementById('smsCode');
    const send = smsForm.querySelector('.otp-btn');
    const msg = document.getElementById('loginMsg');
    let sent = false;
    send.addEventListener('click', async () => {
      const normalized = phone.value.replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^\d]/g, '');
      msg.textContent = '';
      if (!/^09\d{9}$/.test(normalized)) { msg.textContent = 'شماره همراه معتبر وارد کنید.'; return; }
      send.disabled = true;
      try {
        const r = await fetch('/auth/otp/request', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone:normalized})});
        const d = await r.json().catch(()=>({}));
        if (!r.ok) throw new Error(d.detail || 'ارسال کد ناموفق بود.');
        sent = true; msg.textContent = d.development_code ? 'کد آزمایشی: ' + d.development_code : (d.message || 'کد ارسال شد.');
      } catch(e) { msg.textContent = e.message; }
      finally { send.disabled = false; }
    });
    smsForm.addEventListener('submit', async (e) => {
      e.preventDefault(); msg.textContent = '';
      if (!sent) { msg.textContent = 'ابتدا کد تأیید را درخواست کنید.'; return; }
      const normalized = phone.value.replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^\d]/g, '');
      const otp = code.value.replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^\d]/g, '');
      try {
        const r = await fetch('/auth/otp/verify', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone:normalized,code:otp})});
        const d = await r.json().catch(()=>({}));
        if (!r.ok) throw new Error(d.detail || 'کد تأیید معتبر نیست.');
        sessionStorage.setItem(TOKEN_KEY,d.access_token);
        sessionStorage.setItem(USER_KEY,JSON.stringify(d.user));
        location.href = home(d.user);
      } catch(e) { msg.textContent = e.message; }
    });
  }
  const legacyRegister = document.getElementById('formRegister');
  if (legacyRegister) legacyRegister.addEventListener('submit', (e) => { e.preventDefault(); location.href = 'register.html'; });
  const legacyForgot = document.getElementById('formForgot');
  if (legacyForgot) legacyForgot.addEventListener('submit', (e) => { e.preventDefault(); location.href = 'forgot-password.html'; });

  // صفحه‌های عمومی: اگر کاربر واردشده، «ورود» به «پنل من» تبدیل شود
  if (!('guard' in cfg) && !form && token()) {
    const u = JSON.parse(sessionStorage.getItem(USER_KEY) || 'null');
    const a = document.querySelector('.nav-actions a[href="login.html"]');
    if (u && a) {
      a.textContent = 'پنل من'; a.href = home(u);
      const r = document.querySelector('.nav-actions a[href="register.html"]');
      if (r) r.remove();
    }
  }
})();
