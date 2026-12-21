(() => {
  const headers = () => ({ Authorization: `Bearer ${sessionStorage.getItem('sookhtyar_access_token')}`, 'Content-Type': 'application/json' });
  async function api(url, options = {}) {
    const r = await fetch(url, { ...options, headers: headers() });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'ورودی‌ها را بررسی کنید.');
    return d;
  }
  const box = document.createElement('section');
  box.className = 'pc';
  box.innerHTML = `<h2>کدهای تخفیف</h2><form class="fg">
    <label class="pf">نوع<select name="kind"><option value="percent">درصدی</option><option value="fixed">مبلغ ثابت (به واحد پول طرح)</option></select></label>
    <label class="pf">مقدار<input name="value" type="number" min="1" required></label>
    <label class="pf">سقف استفاده<input name="max_uses" type="number" min="1" value="1" required></label>
    <label class="pf">شناسه طرح (اختیاری)<input name="plan_id" type="number" min="1"></label>
    <label class="pf">نوع حساب (اختیاری)<select name="account_type"><option value="">همه</option><option value="station">جایگاه</option><option value="service_company">شرکت خدماتی</option></select></label>
    <label class="pf">شناسه حساب<input name="account_id"></label>
    <label class="pf">شروع<input name="starts_on" type="date"></label>
    <label class="pf">پایان<input name="ends_on" type="date"></label>
    <button class="btn btn-yellow">ساخت کد</button></form><p role="status"></p><div class="tw"></div><ul></ul>`;
  document.head.insertAdjacentHTML('beforeend', '<link rel="stylesheet" href="../css/admin-discounts.css">');
  document.querySelector('main.content').append(box);
  const form = box.querySelector('form'), note = box.querySelector('[role=status]'),
    wrap = box.querySelector('.tw'), log = box.querySelector('ul');
  const fail = e => { note.textContent = e.message; };
  const el = (tag, text) => { const n = document.createElement(tag); n.textContent = text; return n; };
  const button = (text, run) => { const b = el('button', text); b.type = 'button'; b.className = 'btn btn-paper btn-sm'; b.onclick = () => run().catch(fail); return b; };
  async function load() {
    const rows = await api('/admin/discount-codes'), table = document.createElement('table');
    const head = table.insertRow();
    ['کد', 'تخفیف', 'استفاده', 'پایان', 'وضعیت', ''].forEach(t => head.append(el('th', t)));
    rows.forEach(r => {
      const tr = table.insertRow();
      [r.code, r.kind === 'percent' ? `${r.value}٪` : r.value, `${r.uses} از ${r.max_uses}`, r.ends_on || '—', r.is_active ? 'فعال' : 'غیرفعال']
        .forEach(v => tr.insertCell().textContent = v);
      tr.insertCell().append(
        button(r.is_active ? 'غیرفعال‌کردن' : 'فعال‌کردن', async () => { await api(`/admin/discount-codes/${r.id}/toggle`, { method: 'PATCH' }); await load(); }),
        button('سابقه', async () => {
          const items = await api(`/admin/discount-codes/${r.id}/redemptions`);
          log.replaceChildren(...(items.length ? items.map(h => el('li', `${r.code} | ${h.invoice_number} | کاربر ${h.user_id} | تخفیف ${h.discount} | نهایی ${h.final} | ${h.status} | ${h.created_at}`)) : [el('li', 'هنوز استفاده نشده است.')]));
        }));
    });
    wrap.replaceChildren(table);
  }
  form.onsubmit = async e => {
    e.preventDefault();
    const data = Object.fromEntries([...new FormData(form)].filter(([, v]) => v !== ''));
    try { const d = await api('/admin/discount-codes', { method: 'POST', body: JSON.stringify(data) }); note.textContent = `کد ساخته شد: ${d.code}`; await load(); }
    catch (err) { fail(err); }
  };
  load().catch(fail);
})();
