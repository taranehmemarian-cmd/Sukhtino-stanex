(async () => {
  const box = document.createElement('section');
  box.className = 'pc';
  box.innerHTML = '<h2>تاریخچه پرداخت‌ها</h2><label>وضعیت <select></select></label> <input type="search" placeholder="شماره صورتحساب یا کد پیگیری"><p role="status"></p><div style="overflow-x:auto"></div>';
  document.querySelector('main').append(box);
  const select = box.querySelector('select'), search = box.querySelector('input'),
    note = box.querySelector('[role=status]'), wrap = box.lastElementChild;
  const names = { PENDING: 'در انتظار', PAID: 'موفق', FAILED: 'ناموفق', CANCELLED: 'لغوشده', NONE: 'بدون تلاش آنلاین' };
  select.add(new Option('همه', ''));
  Object.entries(names).forEach(([v, t]) => select.add(new Option(t, v)));
  try {
    const res = await fetch('/admin/payments', { headers: { Authorization: `Bearer ${sessionStorage.getItem('sookhtyar_access_token')}` } });
    if (!res.ok) throw new Error('دریافت تاریخچه پرداخت‌ها ممکن نشد.');
    const rows = await res.json();
    const draw = () => {
      const q = search.value.trim();
      const shown = rows.filter(r => (!select.value || (r.attempt_status || 'NONE') === select.value)
        && (!q || `${r.invoice_number} ${r.payment_reference || ''}`.includes(q)));
      const table = document.createElement('table');
      const add = (values, tag) => { const tr = table.insertRow(); values.forEach(v => { const c = document.createElement(tag); c.textContent = v ?? '—'; c.style.padding = '8px'; tr.append(c); }); };
      add(['صورتحساب', 'حساب', 'مبلغ', 'وضعیت صورتحساب', 'تلاش پرداخت', 'روش', 'کد پیگیری', 'زمان (UTC)', 'اشتراک'], 'th');
      shown.forEach(r => add([r.invoice_number, `${r.account_type === 'station' ? 'جایگاه' : 'شرکت'} ${r.account_id}`,
        `${Number(r.amount).toLocaleString('fa-IR')} ${r.currency}`, r.invoice_status, names[r.attempt_status || 'NONE'],
        r.payment_method, r.payment_reference, r.created_at, r.subscription_status], 'td'));
      wrap.replaceChildren(table);
      note.textContent = shown.length ? '' : 'موردی پیدا نشد.';
    };
    select.onchange = search.oninput = draw;
    draw();
  } catch (e) { note.textContent = e.message; }
})();
