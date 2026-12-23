(() => {
  const token = () => sessionStorage.getItem('sookhtyar_access_token');
  const api = async (u, o = {}) => {
    const r = await fetch(u, { ...o, headers: { Authorization: 'Bearer ' + token() } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || 'خطا در دریافت اطلاعات');
    return d;
  };
  const el = (tag, text, css) => { const n = document.createElement(tag); n.textContent = text || ''; if (css) n.style.cssText = css; return n; };
  const card = 'border:1px solid #8886;border-radius:12px;padding:12px;margin:8px 0';
  const btn = 'font:inherit;background:#f5b301;color:#111;border:0;border-radius:8px;padding:10px 16px;cursor:pointer';

  // فقط موبایل
  const style = el('style', `@media (max-width:768px){
    html,body{max-width:100%;overflow-x:hidden}
    main,section,.panel-box,.pc{min-width:0;max-width:100%}
    main table{display:block;overflow-x:auto}
    input,select,textarea{max-width:100%;font-size:16px!important}
    img,canvas{max-width:100%}
    .middle-grid,.islands-grid,.grid2,.form-grid{grid-template-columns:minmax(0,1fr)!important}
  }`);
  document.head.append(style);

  // مانیتورینگ با وضعیت واقعی تجهیزات جایگاه
  async function monitoring() {
    const grid = document.querySelector('.islands-grid'); if (!grid) return;
    const names = { ACTIVE: 'فعال', INACTIVE: 'غیرفعال', NEEDS_REPAIR: 'نیازمند تعمیر', OUT_OF_SERVICE: 'خارج از سرویس' };
    grid.replaceChildren(el('p', 'در حال دریافت وضعیت…'));
    async function load() {
      try {
        const items = (await api('/station-assets')).assets || [];
        grid.replaceChildren(...items.map(a => {
          const c = el('div', '', card);
          c.append(el('b', a.name), el('p', names[a.status] || a.status, `color:${a.status === 'ACTIVE' ? '#22a55a' : '#e5484d'}`));
          return c;
        }));
        if (!items.length) grid.append(el('p', 'هنوز تجهیزی برای این جایگاه ثبت نشده است.'));
      } catch (e) { grid.replaceChildren(el('p', e.message)); }
    }
    load(); setInterval(load, 30000);
  }

  // مدیر سامانه: فعال/غیرفعال و حذف
  async function manage() {
    const kind = (location.pathname.match(/\/admin\/(users|companies|stations)\.html/) || [])[1];
    const main = document.querySelector('main'); if (!kind || !main) return;
    const box = el('section', '', 'margin:16px 0'); main.append(box);
    if (kind === 'users') { const old = document.getElementById('usersTable'); if (old) (old.closest('table') || old).style.display = 'none'; }
    const when = v => v ? new Date(v.includes('T') ? v : v.replace(' ', 'T') + 'Z').toLocaleString('fa-IR') : 'ثبت نشده';
    async function load(msg) {
      try {
        const { items } = await api('/admin/manage/' + kind);
        box.replaceChildren(el('h3', 'مدیریت وضعیت و حذف'));
        if (msg) box.append(el('p', msg, 'color:#e5484d'));
        if (kind === 'stations') { const a = el('a', 'افزودن جایگاه', btn + ';display:inline-block;text-decoration:none'); a.href = 'station-add.html'; box.append(a); }
        for (const x of items) {
          const row = el('div', '', card + ';display:flex;flex-wrap:wrap;gap:8px;align-items:center');
          const info = el('div', '', 'flex:1;min-width:180px');
          info.append(el('b', x.name), el('span', x.is_active ? ' · فعال' : ' · غیرفعال', `color:${x.is_active ? '#22a55a' : '#e5484d'}`));
          if (kind === 'users') info.append(el('p', `ساخت حساب: ${when(x.created_at)} | آخرین ورود: ${when(x.login_at)} | خروج: ${when(x.logout_at)}`));
          const run = (method, q = '') => api(`/admin/manage/${kind}/${x.id}${q}`, { method }).then(() => load()).catch(e => load(e.message));
          const pill = 'font:inherit;border-radius:999px;padding:8px 16px;cursor:pointer;background:transparent;border:1.5px solid ';
          const toggle = el('button', x.is_active ? 'غیرفعال‌سازی' : 'فعال‌سازی', pill + (x.is_active ? '#f59e0b;color:#f59e0b' : '#22a55a;color:#22a55a'));
          toggle.onclick = () => run('PATCH', '?is_active=' + !x.is_active);
          const del = el('button', 'حذف', pill + '#e5484d;color:#e5484d');
          del.onclick = () => confirm(`«${x.name}» حذف شود؟`) && run('DELETE');
          row.append(info, toggle, del); box.append(row);
        }
      } catch (e) { box.replaceChildren(el('p', e.message)); }
    }
    load();
  }

  // ثبت زمان خروج
  document.addEventListener('click', e => {
    if (e.target.closest('a,button')?.textContent.includes('خروج') && token())
      fetch('/auth/logout', { method: 'POST', keepalive: true, headers: { Authorization: 'Bearer ' + token() } });
  }, true);

  // صفحه تکنسین‌ها: ظاهر کارتی و دکمه افزودن
  function companyTechs() {
    if (!/\/company\/technician(s|-add)\.html/.test(location.pathname)) return;
    style.textContent += `main form{max-width:640px;display:grid;gap:14px;padding:20px;border:1px solid #8886;border-radius:16px}
      main form input,main form select{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #8888;font:inherit}
      main tbody tr:hover{background:#f5b30118} main td,main th{padding:14px 10px}`;
    const main = document.querySelector('main');
    if (main && location.pathname.endsWith('technicians.html') && !main.querySelector('a[href*="technician-add"]')) {
      const a = el('a', '+ افزودن تکنسین', btn + ';display:inline-block;margin:8px 0;text-decoration:none'); a.href = 'technician-add.html'; main.prepend(a);
    }
  }

  // سابقه پذیرش مأموریت با تاریخ و ساعت
  async function acceptLog() {
    if (!location.pathname.endsWith('/technician/history.html')) return;
    const box = el('section', '', 'margin:16px 0');
    // محتوای صفحه بعداً ساخته می‌شود؛ بخش را دوباره سر جایش بگذار
    setInterval(() => { const m = document.querySelector('main'); if (m && !box.isConnected) m.append(box); }, 500);
    try {
      const { items } = await api('/technician/accept-log');
      box.append(el('h3', 'سابقه پذیرش مأموریت‌ها'));
      if (!items.length) box.append(el('p', 'هنوز پذیرشی ثبت نشده است.'));
      for (const x of items) box.append(el('p', `مأموریت شماره ${x.fault_id} · پذیرش: ${new Date(x.created_at.replace(' ', 'T') + 'Z').toLocaleString('fa-IR')}`, card));
    } catch (e) { box.append(el('p', e.message)); }
  }

  async function analysis() {
    if (!location.pathname.endsWith('/panel/reports.html')) return;
    const box = el('section', '', card);
    box.append(el('h3', 'خرابی‌های پرتکرار تجهیزات (سازمانی)'));
    try {
      const { items } = await api('/station/fault-analysis');
      if (!items.length) box.append(el('p', 'هنوز خرابی ثبت نشده است.'));
      for (const x of items) box.append(el('p', `${x.name}: ${x.total.toLocaleString('fa-IR')} خرابی`));
    } catch (e) { box.append(el('p', '🔒 ' + e.message)); }
    setInterval(() => { const m = document.querySelector('main'); if (m && !box.isConnected) m.append(box); }, 500);
  }

  const start = () => { analysis(); acceptLog(); companyTechs(); manage(); monitoring(); };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start();
})();
