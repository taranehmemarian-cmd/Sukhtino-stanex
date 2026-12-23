// منوی همبرگری موبایل، دکمهٔ برگشت و نمایش سطح دسترسی اشتراک (مشترک همهٔ صفحه‌ها)
(() => {
  const parts = location.pathname.split('/');
  const page = parts.pop() || 'index.html';
  const folder = parts.pop();
  const isPanel = ['panel', 'operator', 'technician', 'company', 'admin'].includes(folder);
  const el = (tag, cls, html) => { const n = document.createElement(tag); n.className = cls || ''; if (html) n.innerHTML = html; return n; };
  const goBack = () => {
    if (history.length > 1 && document.referrer.startsWith(location.origin)) history.back();
    else location.href = isPanel && page !== 'dashboard.html' ? 'dashboard.html' : '/site/index.html';
  };
  // صفحهٔ برگشتی از حافظهٔ مرورگر بعد از خروج نباید نمایش داده شود
  window.addEventListener('pageshow', (e) => {
    if (e.persisted && isPanel && !sessionStorage.getItem('sookhtyar_access_token')) location.replace('../login.html');
  });

  // دکمهٔ برگشت گوشی در تب‌های صفحهٔ ورود
  const original = window.switchView;
  if (original) {
    window.switchView = (view) => {
      if (view !== 'login' && !history.state?.view) history.pushState({ view }, '');
      else if (view === 'login' && history.state?.view) return history.back();
      original(view);
    };
    window.addEventListener('popstate', (e) => original(e.state?.view || 'login'));
  }

  if (!isPanel) {
    if (page !== 'index.html') {
      const b = el('button', 'ash-back', 'بازگشت →');
      b.type = 'button'; b.addEventListener('click', goBack); document.body.append(b);
    }
    return;
  }

  const FEATURE = {
    reports: 'گزارش‌ها', exports: 'خروجی گرفتن از گزارش', maintenance: 'سرویس و نگهداری',
    technician_management: 'مدیریت تعمیرکاران', advanced_analytics: 'تحلیل پیشرفته',
    monitoring: 'مانیتورینگ جایگاه', operator_management: 'مدیریت اپراتورها', basic_faults: 'ثبت و پیگیری خرابی', basic_notifications: 'اعلان‌های پایه'
  };
  const TIER = { free: 'رایگان', pro: 'Pro', enterprise: 'سازمانی' };
  const featureOf = (href) => {
    const file = (href || '').split('?')[0].split('/').pop();
    if (folder === 'company' && /^report/.test(file)) return 'advanced_analytics';
    if (folder === 'panel' && /^report-export/.test(file)) return 'advanced_analytics';
    if (/^report-export/.test(file)) return 'exports';
    if (/^reports/.test(file)) return 'reports';
    if (/^(maint|maintenance)/.test(file) || (folder === 'company' && file === 'calendar.html')) return 'maintenance';
    if (/^technician(s|-add|-edit|-profile|-status)\.html/.test(file) || (folder === 'panel' && file === 'calendar.html')) return 'technician_management';
    return null;
  };

  const start = () => {
    document.body.classList.add('ash-panel');
    const bar = el('header', 'ash-bar', '<button type="button" aria-label="منو" aria-expanded="false">☰</button><b>سوختینو</b><button type="button" aria-label="بازگشت">←</button>');
    const [menuButton, backButton] = bar.querySelectorAll('button');
    const shade = el('div', 'ash-shade');
    const drawer = el('nav', 'ash-drawer');
    const seen = new Set();
    document.querySelectorAll('.sidebar a[href], .sy-sidebar a[href], aside.side a[href]').forEach((a) => {
      const href = a.getAttribute('href');
      if (href.startsWith('#') || a.matches('[data-logout]') || seen.has(href) || a.matches('.brand, .sy-brand') || /index\.html|login/.test(href)) return;
      seen.add(href);
      const link = el('a', href === page ? 'on' : '');
      link.href = href;
      link.textContent = (a.querySelector('.sy-label') || a).textContent.trim() || a.getAttribute('aria-label') || '';
      drawer.append(link);
    });
    if (!seen.size) drawer.append(Object.assign(el('a'), { href: 'dashboard.html', textContent: 'داشبورد' }));
    const end = el('div', 'ash-end', '<a href="/site/index.html">🌐 وب‌سایت عمومی</a><a href="#">🚪 خروج از حساب</a>');
    end.lastChild.addEventListener('click', (e) => {
      e.preventDefault();
      ['sookhtyar_access_token', 'sookhtyar_user', 'sy_login_time'].forEach((k) => sessionStorage.removeItem(k));
      location.replace('/site/index.html');
    });
    drawer.append(end);

    // باز شدن منو یک گام در تاریخچه می‌سازد تا دکمهٔ برگشت گوشی آن را ببندد
    const show = (open) => {
      drawer.classList.toggle('open', open); shade.classList.toggle('open', open);
      menuButton.setAttribute('aria-expanded', open);
    };
    menuButton.addEventListener('click', () => { history.pushState({ drawer: true }, ''); show(true); });
    shade.addEventListener('click', () => history.back());
    window.addEventListener('popstate', (e) => show(Boolean(e.state?.drawer)));
    drawer.addEventListener('click', (e) => {
      const link = e.target.closest('a');
      if (!link || link.getAttribute('href') === '#') return;
      e.preventDefault();
      if (history.state?.drawer) { history.replaceState(null, ''); history.back(); }
      show(false);
      setTimeout(() => { location.href = link.href; }, 60);
    });
    backButton.addEventListener('click', () => {
      if (drawer.classList.contains('open')) {
        if (history.state?.drawer) history.back();
        else show(false);
        return;
      }
      goBack();
    });
    document.body.append(bar, shade, drawer);
    plans(drawer);
  };

  async function plans(drawer) {
    const token = sessionStorage.getItem('sookhtyar_access_token');
    if (!token || folder === 'admin') return;
    let data;
    try {
      const r = await fetch('/subscriptions/me/features', { headers: { Authorization: 'Bearer ' + token } });
      if (!r.ok) return;
      data = await r.json();
    } catch { return; }
    const has = (f) => !f || data.features.includes(f);
    const need = (f) => (data.tiers.pro.includes(f) ? 'Pro' : 'سازمانی');
    const mark = () => document.querySelectorAll('a[href]').forEach((a) => {
      const f = featureOf(a.getAttribute('href'));
      if (!has(f)) { a.classList.add('ash-lock'); a.title = 'نیازمند اشتراک ' + need(f); }
    });
    mark();
    new MutationObserver(mark).observe(document.body, { childList: true, subtree: true });

    const dialog = el('dialog', 'ash-dialog');
    // ردیف‌های هر پنل مطابق قوانین واقعی دسترسی در بک‌اند (null = همه طرح‌ها)
    const ACCESS = {
      panel: [['ثبت، تأیید و پیگیری خرابی، جزئیات و گزارش', null], ['تأیید نهایی تعمیر', null], ['اعلان‌ها', null],
        ['تعداد اپراتور', ['۱ نفر', 'تا ۵ نفر', 'نامحدود']], ['بازنشانی رمز اپراتور', 'operator_management'], ['مانیتورینگ جایگاه', 'monitoring'],
        ['تکنسین‌ها و مأموریت‌ها', 'technician_management'], ['سرویس و نگهداری، تاریخچه تعمیرات', 'maintenance'], ['گزارش‌های عملکرد', 'reports'],
        ['خروجی گرفتن از گزارش', 'advanced_analytics'], ['تحلیل خرابی تجهیزات', 'advanced_analytics']],
      company: [['درخواست‌ها و مأموریت‌ها', null], ['اعلان‌ها', null], ['مدیریت تعمیرکاران', 'technician_management'],
        ['سرویس، نگهداری و تقویم', 'maintenance'], ['گزارش‌ها و عملکرد', 'advanced_analytics'], ['خروجی گرفتن از گزارش', 'advanced_analytics']],
      operator: [['ثبت و پیگیری خرابی', null], ['اعلان‌ها', null], ['گزارش‌ها', 'reports'], ['خروجی گرفتن از گزارش', 'exports']],
      technician: [['پذیرش مأموریت و ثبت گزارش تعمیر', null], ['سوابق مأموریت و عملکرد من', null], ['اعلان‌ها', null]],
    };
    const cell = (f, t, i) => Array.isArray(f) ? f[i] : (!f || data.tiers[t].includes(f) ? '✅' : '🔒');
    const now = (t) => t === data.tier ? ' class="ash-now"' : '';
    const rows = (ACCESS[folder] || []).map(([label, f]) => `<tr><td>${label}</td>${Object.keys(TIER).map((t, i) => `<td${now(t)}>${cell(f, t, i)}</td>`).join('')}</tr>`).join('');
    dialog.innerHTML = `<b>طرح فعلی شما: ${TIER[data.tier] || data.tier}</b><table><tr><th>قابلیت</th>${Object.keys(TIER).map((t) => `<th${now(t)}>${TIER[t]}</th>`).join('')}</tr>${rows}</table><form method="dialog"><button>بستن</button></form>`;
    const chip = el('button', 'ash-tier', `طرح ${TIER[data.tier] || data.tier} — سطح دسترسی`);
    chip.type = 'button';
    chip.addEventListener('click', () => dialog.showModal());
    document.body.append(dialog, chip);

    const feature = featureOf(page);
    const main = document.querySelector('main, .main-content, .mainp');
    if (!main) return;
    const locked = !has(feature);
    const partial = !locked && feature === 'reports' && !has('advanced_analytics');
    if (!locked && !partial) return;
    const upgrade = ['company', 'panel'].includes(folder) ? ' <a href="subscription.html">ارتقای اشتراک</a>' : ' برای ارتقا با مدیر مجموعه هماهنگ کنید.';
    const banner = el('div', 'ash-banner', locked
      ? `🔒 «${FEATURE[feature]}» در طرح ${TIER[data.tier]} فعال نیست و اشتراک ${need(feature)} لازم دارد.${upgrade}`
      : `🔒 تحلیل پیشرفته (روند خرابی و تجهیزات) فقط در طرح سازمانی فعال است.${upgrade}`);
    main.prepend(banner);
    if (locked) {
      const dim = () => [...main.children].forEach((c) => { if (c !== banner) { c.classList.add('ash-disabled'); c.inert = true; } });
      dim();
      new MutationObserver(dim).observe(main, { childList: true });
    }
  }

  // صبر تا سایدبارهای ساخته‌شده با جاوااسکریپت آماده شوند
  if (document.readyState === 'complete') start(); else window.addEventListener('load', start);
})();
