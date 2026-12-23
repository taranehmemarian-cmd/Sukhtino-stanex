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

/* تاریخ شمسی: نمایش تاریخ‌ها و انتخابگر تاریخ در همه پنل‌ها */
(() => {
  const TZ = 'Asia/Tehran';
  const day = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit'});
  const time = new Intl.DateTimeFormat('fa-IR', {timeZone: TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
  const parts = new Intl.DateTimeFormat('en-US-u-ca-persian', {timeZone: 'UTC', year: 'numeric', month: 'numeric', day: 'numeric'});
  const jalali = d => Object.fromEntries(parts.formatToParts(d).map(p => [p.type, parseInt(p.value, 10)]));
  const RE = /\b(20\d\d-\d\d-\d\d)(?:[ T](\d\d:\d\d(?::\d\d(?:\.\d+)?)?)(Z|[+-]\d\d:\d\d)?)?/g;
  const show = (all, d, t, z) => {
    const x = new Date(t ? `${d}T${t.slice(0, 8)}${z || 'Z'}` : `${d}T12:00:00Z`);
    return isNaN(x) ? all : day.format(x) + (t ? ' ساعت ' + time.format(x) : '');
  };
  const months = 'فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند'.split(' ');
  function toISO(y, m, d) {
    const x = new Date(Date.UTC(y + 621, 2, 15, 12));
    for (let i = 0; i < 400; i++, x.setUTCDate(x.getUTCDate() + 1)) {
      const j = jalali(x);
      if (j.year === y && j.month === m && j.day === d) return x.toISOString().slice(0, 10);
    }
    return '';
  }
  function picker(input) {
    if (input.dataset.jalali) return;
    input.dataset.jalali = '1';
    const now = jalali(new Date()).year;
    const make = (label, list) => {
      const s = document.createElement('select');
      s.required = input.required;
      s.add(new Option(label, ''));
      list.forEach(([v, t]) => s.add(new Option(t, v)));
      return s;
    };
    const num = n => n.toLocaleString('fa-IR', {useGrouping: false});
    const d = make('روز', Array.from({length: 31}, (_, i) => [i + 1, num(i + 1)]));
    const m = make('ماه', months.map((n, i) => [i + 1, n]));
    const y = make('سال', Array.from({length: 12}, (_, i) => [now - 6 + i, num(now - 6 + i)]));
    const box = document.createElement('span');
    box.style.cssText = 'display:flex;gap:6px';
    box.append(d, m, y);
    input.after(box);
    const native = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    const load = () => {
      const v = native.get.call(input);
      const j = v ? jalali(new Date(v + 'T12:00:00Z')) : {};
      d.value = j.day || ''; m.value = j.month || ''; y.value = j.year || '';
    };
    Object.defineProperty(input, 'value', {
      get: () => native.get.call(input),
      set: v => { native.set.call(input, v); load(); }
    });
    box.addEventListener('change', () => {
      native.set.call(input, y.value && m.value && d.value ? toISO(+y.value, +m.value, +d.value) : '');
      input.dispatchEvent(new Event('change', {bubbles: true}));
    });
    input.form?.addEventListener('reset', () => setTimeout(load));
    input.type = 'hidden';
    load();
  }
  function walk(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = root.nodeType === 3 ? root : w.nextNode(); n; n = w.nextNode()) {
      if (/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentNode?.nodeName)) continue;
      const out = n.nodeValue.replace(RE, show);
      if (out !== n.nodeValue) n.nodeValue = out;
    }
    root.querySelectorAll?.('input[type=date]').forEach(picker);
  }
  const start = () => {
    walk(document.body);
    new MutationObserver(list => list.forEach(r => r.type === 'characterData' ? walk(r.target) : r.addedNodes.forEach(walk)))
      .observe(document.body, {childList: true, subtree: true, characterData: true});
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start();
})();
