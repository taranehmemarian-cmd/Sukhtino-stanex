// منوی کناری ثابت و مشترک همهٔ صفحه‌های مدیر جایگاه
(() => {
  const I = (d) => `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">${d}</svg>`;
  const NAV = [
    ['dashboard.html', 'داشبورد و مانیتورینگ', '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>'],
    ['stations.html', 'وضعیت نازل‌ها و تجهیزات', '<path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>'],
    ['faults.html', 'مدیریت و تایید خرابی‌ها', '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>'],
    ['calendar.html', 'تکنسین‌ها و ماموریت‌ها', '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>'],
    ['maint-history.html', 'تاریخچه تعمیرات و سرویس', '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.1L3.5 17.2a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.1-5.4l-2.6 2.6-2.2-.6-.6-2.2z"/>'],
    ['reports.html', 'گزارش‌های عملکرد', '<path d="M18 20V10M12 20V4M6 20v-6"/>'],
    ['assets-operators.html', 'امکانات، قطعات و اپراتورها', '<path d="M21 8 12 3 3 8v8l9 5 9-5zM3 8l9 5 9-5M12 13v8"/>'],
    ['subscription.html', 'اشتراک و صورتحساب', '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/>'],
    ['settings.html', 'تنظیمات جایگاه', '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M19.1 4.9 17 7M7 17l-2.1 2.1"/>'],
  ];
  // صفحه‌های فرعی، مورد اصلی خود را در منو روشن نگه می‌دارند
  const file = location.pathname.split('/').pop();
  const current = /^(fault|filter)/.test(file) ? 'faults.html' : /^operator-add/.test(file) ? 'assets-operators.html'
    : /^station-profile/.test(file) ? 'stations.html' : /^report/.test(file) ? 'reports.html'
    : /^settings/.test(file) ? 'settings.html' : /^maint/.test(file) ? 'maint-history.html' : file;

  const aside = document.createElement('aside');
  aside.className = 'sidebar msb';
  aside.innerHTML = `<div>
      <div class="sidebar-brand">${I('<path d="M3 22V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v17M15 10h2a2 2 0 0 1 2 2v4a2 2 0 0 0 4 0V9.8L18 4M3 22h12M7 8h4"/>')}
<div class="brand-title">سوخت<span>ینو</span></div>    
  </div>
      <div class="station-status-box"><strong>پنل مدیریت جایگاه</strong><span class="online-badge"><span class="online-dot"></span><span id="msbStations">در حال دریافت…</span></span></div>
      <ul class="nav-menu">${NAV.map(([href, label, d]) => `<li class="nav-item${href === current ? ' active' : ''}"><a href="${href}">${I(d)}<span>${label}</span></a></li>`).join('')}</ul>
    </div>
    <div class="sidebar-profile">
      <div class="profile-info"><img src="../img/role-manager.webp" alt="" class="profile-avatar"><div class="profile-text"><h4>مدیر جایگاه</h4><span>مدیر جایگاه</span></div></div>
      <a href="notifications.html" class="notif-icon-btn" title="اعلان‌ها" aria-label="اعلان‌ها">${I('<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/>')}</a>
      <a href="#" class="notif-icon-btn" data-logout title="خروج از حساب" aria-label="خروج از حساب">↪</a>
    </div>`;
  const old = document.querySelector('body > aside');
  if (old) old.replaceWith(aside); else document.body.prepend(aside);
  document.body.classList.add('msb-on');

  try { const u = JSON.parse(sessionStorage.getItem('sookhtyar_user') || 'null'); if (u) aside.querySelector('h4').textContent = u.full_name || u.username; } catch {}
  aside.querySelector('[data-logout]').addEventListener('click', (e) => {
    e.preventDefault();
    ['sookhtyar_access_token', 'sookhtyar_user'].forEach((k) => sessionStorage.removeItem(k));
    location.replace('/site/index.html');
  });
  fetch('/stations', { headers: { Authorization: 'Bearer ' + sessionStorage.getItem('sookhtyar_access_token') } })
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((d) => { aside.querySelector('#msbStations').textContent = `${(d.stations || []).length.toLocaleString('fa-IR')} جایگاه متصل`; })
    .catch(() => { aside.querySelector('#msbStations').textContent = 'وضعیت نامشخص'; });
})();
