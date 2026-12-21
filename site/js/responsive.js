// هدر موبایل + نوار تب پایین + برچسب سلول‌های جدول (برای نمایش کارتی). فقط از روی منوی کناری موجود ساخته می‌شود.
(() => {
  const side = document.querySelector('.side');
  if (!side) return;
  const IC = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    list: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    bell: '<circle cx="12" cy="12" r="5" fill="currentColor"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    chart: '<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
    cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    tool: '<path d="M14 6a4 4 0 0 0 5 5l-9 9a2.8 2.8 0 0 1-4-4l9-9a4 4 0 0 0-1-1z"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 21a7 7 0 0 1 14 0M16 4.5a3.5 3.5 0 0 1 0 7M22 21a7 7 0 0 0-4-6"/>',
    pin: '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>'
  };
  const icon = (href, text) => {
    const k = href + ' ' + text;
    if (/notif|اعلان/.test(k)) return IC.bell;
    if (/history|سوابق|تاریخچه|track|پیگیری/.test(k)) return IC.undo;
    if (/settings|account|حساب|تنظیمات|profile/.test(k)) return IC.user;
    if (/new-fault|ثبت خرابی|افزودن/.test(k)) return IC.plus;
    if (/report|گزارش‌ها|تحلیل/.test(k)) return IC.chart;
    if (/calendar|تقویم/.test(k)) return IC.cal;
    if (/maint|نگهداری|سرویس/.test(k)) return IC.tool;
    if (/technician|تعمیرکار|users|کاربر/.test(k)) return IC.users;
    if (/station|جایگاه/.test(k)) return IC.pin;
    if (/dashboard|نمای کلی|داشبورد/.test(k)) return IC.grid;
    return IC.list;
  };
  const svg = (p) => `<svg viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;

  const brand = side.querySelector('.brand');
  const role = (side.querySelector('small') || {}).textContent || '';
  const dateEl = document.querySelector('.top span:last-child');
  const links = [...side.querySelectorAll('a.nl')];

  // هدر بالا
  const head = document.createElement('header');
  head.className = 'mhead';
  head.innerHTML = `${brand ? brand.outerHTML : ''}<div class="mmeta"><b>${role}</b>${dateEl ? dateEl.textContent : ''}</div>`;
  document.body.prepend(head);

  // نوار تب پایین: تا ۴ مورد؛ اگر بیشتر بود، دکمهٔ «بیشتر»
  const bar = document.createElement('nav');
  bar.className = 'tabbar';
  bar.setAttribute('aria-label', 'ناوبری اصلی');
  const active = links.findIndex((a) => a.classList.contains('on'));
  let shown = links.length <= 5 ? links : links.slice(0, 4);
  if (links.length > 5 && active > 3) shown = [...links.slice(0, 3), links[active]];
  bar.innerHTML = shown.map((a) =>
    `<a href="${a.getAttribute('href')}" class="${a.classList.contains('on') ? 'on' : ''}"${a.classList.contains('on') ? ' aria-current="page"' : ''}>${svg(icon(a.getAttribute('href'), a.textContent))}<span>${a.textContent}</span></a>`).join('');
  if (links.length > 5) {
    const more = document.createElement('button');
    more.type = 'button';
    more.setAttribute('aria-expanded', 'false');
    more.innerHTML = `${svg(IC.menu)}<span>بیشتر</span>`;
    more.addEventListener('click', () => more.setAttribute('aria-expanded', document.body.classList.toggle('menu-open')));
    bar.append(more);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { document.body.classList.remove('menu-open'); more.setAttribute('aria-expanded', 'false'); } });
  }
  document.body.append(bar);

  // برچسب ستون برای نمایش کارتی جدول‌ها
  document.querySelectorAll('.tw table').forEach((t) => {
    const hs = [...t.querySelectorAll('thead th')].map((h) => h.textContent.trim());
    t.querySelectorAll('tbody tr').forEach((r) => [...r.children].forEach((c, i) => c.setAttribute('data-label', hs[i] || '')));
  });
})();
