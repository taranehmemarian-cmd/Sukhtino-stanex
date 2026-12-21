/* سایدبار مشترک سوخت‌یار (تکنسین / اپراتور)
   در هر صفحه:  <link rel="stylesheet" href="./sidebar.css">
                <script src="./sidebar.js" defer data-role="operator"></script>
   اگر data-role نباشد، نقش «technician» است. */
(function () {
  'use strict';

  var SCRIPT = document.currentScript;
  var ROLE = (SCRIPT && SCRIPT.getAttribute('data-role')) || window.SY_ROLE || 'technician';

  var ICON = {
    home:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/><path d="M10 19.5v-5h4v5"/></svg>',
    wrench: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.1L3.5 17.2a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.1-5.4l-2.6 2.6-2.2-.6-.6-2.2z"/></svg>',
    tasks:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6h11M9 12h11M9 18h11"/><path d="M3.5 6l1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2"/></svg>',
    bell:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 16v-5a6 6 0 1 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/></svg>',
    gear:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    logout: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4"/><path d="M16 8l4 4-4 4M20 12H9"/></svg>'
  };

  var ROLES = {
    technician: {
      label: 'منوی تکنسین',
      sub: '',
      statusBox: true,
      logoutIcon: '🚪',
      nav: [
        { href: 'dashboard.html',     icon: '🏠', label: 'داشبورد',          match: ['dashboard.html', 'technician.html'] },
        { href: 'missions.html',      icon: '🚚', label: 'مأموریت‌های من',    match: ['missions.html', 'mission-detail.html', 'mission-accepted.html', 'mission-rejected.html', 'progress.html', 'progress-saved.html', 'completion-sent.html'] },
        { href: 'history.html',       icon: '🕒', label: 'سوابق مأموریت',     match: ['history.html'] },
        { href: 'performance.html',   icon: '📊', label: 'عملکرد من',         match: ['performance.html'] },
        { href: 'notifications.html', icon: '🔔', label: 'اعلان‌ها',          match: ['notifications.html', 'notif-history.html'] },
        { href: 'settings.html',      icon: '⚙️', label: 'پروفایل و تنظیمات', match: ['settings.html', 'settings-saved.html'] }
      ]
    },
    operator: {
      label: 'منوی اپراتور',
      sub: 'پنل کاربری اپراتور',
      statusBox: false,
      logoutIcon: ICON.logout,
      nav: [
        { href: 'dashboard.html',     icon: ICON.home,   label: 'داشبورد',        match: ['dashboard.html'] },
        { href: 'faults.html',        icon: ICON.wrench, label: 'گزارش خرابی‌ها', match: ['faults.html', 'new-fault.html', 'fault-edit.html', 'fault-sending.html', 'fault-sent.html'] },
        { href: 'fault-track.html',   icon: ICON.tasks,  label: 'وضعیت تعمیرات',  match: ['fault-track.html'] },
        { href: 'notifications.html', icon: ICON.bell,   label: 'اطلاع‌رسانی‌ها', match: ['notifications.html', 'notif-history.html'] },
        { href: 'reports.html',       icon: '📊',         label: 'گزارش‌های من',    match: ['reports.html'] },
        { href: 'account.html',       icon: ICON.gear,   label: 'تنظیمات',        match: ['account.html', 'account-saved.html'] }
      ]
    }
  };
  var CFG = ROLES[ROLE] || ROLES.technician;

  function safeGet(store, key) { try { return store.getItem(key); } catch (e) { return null; } }
  function safeSet(store, key, val) { try { store.setItem(key, val); } catch (e) {} }

  function currentPage() {
    var p = (location.pathname.split('/').pop() || '').toLowerCase();
    if (!p || p.indexOf('.') === -1) p = p ? p + '.html' : 'dashboard.html';
    return p;
  }
  function toFa(s) { return String(s).replace(/\d/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'[d]; }); }

  function loginTime() {
    var t = safeGet(sessionStorage, 'sy_login_time');
    if (!t) {
      var n = new Date();
      t = ('0' + n.getHours()).slice(-2) + ':' + ('0' + n.getMinutes()).slice(-2);
      safeSet(sessionStorage, 'sy_login_time', t);
    }
    return toFa(t);
  }

  function build() {
    var page = currentPage();
    var aside = document.createElement('aside');
    aside.className = 'sy-sidebar';
    aside.setAttribute('aria-label', CFG.label);

    var links = CFG.nav.map(function (i) {
      var active = i.match.indexOf(page) !== -1;
      return '<a href="' + i.href + '"' + (active ? ' class="active" aria-current="page"' : '') + ' title="' + i.label + '">' +
        '<span class="sy-ico">' + i.icon + '</span><span class="sy-label">' + i.label + '</span></a>';
    }).join('');

    var status = CFG.statusBox
      ? '<div class="sy-status-box" id="syStatusBox" role="button" tabindex="0" title="تغییر وضعیت آنلاین / آفلاین">' +
          '<div class="sy-status-title"><span>●</span><span class="sy-status-text" id="syStatusText">آنلاین هستید</span></div>' +
          '<div class="sy-status-meta">آخرین ورود: امروز، ' + loginTime() + '</div>' +
        '</div>'
      : '';

    aside.innerHTML =
      '<div>' +
        '<a class="sy-brand" href="dashboard.html"><span class="sy-brand-name">سوخت‌یار</span><span class="sy-brand-icon">⛽</span></a>' +
        (CFG.sub ? '<div class="sy-sub">' + CFG.sub + '</div><div class="sy-divider"></div>' : '') +
        '<nav class="sy-nav">' + links + '</nav>' +
      '</div>' +
      '<div class="sy-bottom">' + status +
        '<a class="sy-logout" href="#" data-logout title="خروج"><span class="sy-ico">' + CFG.logoutIcon + '</span><span class="sy-label">خروج</span></a>' +
      '</div>';
    return aside;
  }

  function wire(aside) {
    var box = aside.querySelector('#syStatusBox');
    if (box) {
      var text = aside.querySelector('#syStatusText');
      var online = safeGet(localStorage, 'sy_online') !== '0';
      var render = function () {
        box.classList.toggle('offline', !online);
        text.textContent = online ? 'آنلاین هستید' : 'آفلاین هستید';
      };
      var toggle = function () { online = !online; safeSet(localStorage, 'sy_online', online ? '1' : '0'); render(); };
      render();
      box.addEventListener('click', toggle);
      box.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    }
    aside.querySelector('[data-logout]').addEventListener('click', function (e) {
      e.preventDefault();
      ['sookhtyar_access_token', 'sookhtyar_user', 'sy_login_time'].forEach(function (k) { try { sessionStorage.removeItem(k); } catch (x) {} });
      location.replace('/site/index.html');
    });
  }

  function purgeOld() {
    document.querySelectorAll('body > aside:not(.sy-sidebar), aside.side, .layout > aside:not(.sy-sidebar)').forEach(function (el) { el.remove(); });
  }

  function init() {
    if (document.querySelector('.sy-sidebar')) return;
    var aside = build();
    var mount = document.getElementById('sy-sidebar-mount');
    if (mount) { mount.replaceWith(aside); } else { document.body.insertBefore(aside, document.body.firstChild); }
    document.body.classList.add('sy-has-sidebar');
    wire(aside);
    purgeOld();
    new MutationObserver(purgeOld).observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
