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
    a.addEventListener('click', (e) => { e.preventDefault(); clear(); location.href = cfg.login; }));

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
    me().then((u) => { if (u) location.replace(home(u)); });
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
        location.href = home(u);
      } catch (err) {
        msg.textContent = err.message || 'ورود ناموفق بود.';
      } finally { btn.disabled = false; }
    });
  }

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
