(() => {
  const token = () => sessionStorage.getItem('sookhtyar_access_token');
  const headers = () => ({ Authorization: `Bearer ${token()}`, 'Content-Type': 'application/json' });
  const money = (n, c) => `${new Intl.NumberFormat('fa-IR').format(Number(n || 0))} ${c === 'IRR' ? 'ریال' : (c || '')}`;
  const faDate = v => v ? new Date(v + (String(v).length === 10 ? 'T00:00:00' : '')).toLocaleDateString('fa-IR') : '—';
  const status = v => ({ ACTIVE:'فعال', PENDING:'در انتظار پرداخت', EXPIRED:'منقضی', CANCELLED:'غیرفعال/لغو شده', PAID:'پرداخت شده', UNPAID:'پرداخت نشده', VOID:'باطل' })[v] || v;
  const tier = v => ({ free:'رایگان', pro:'حرفه‌ای', enterprise:'سازمانی' })[v] || 'رایگان';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function api(url, options = {}) {
    const r = await fetch(url, { ...options, headers: { ...headers(), ...(options.headers || {}) } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || 'خطا در ارتباط با سرور');
    return d;
  }
  const msg = document.getElementById('billingMsg');
  function notice(t, bad = false) { if (msg) { msg.textContent = t; msg.className = bad ? 'al e' : 'al s'; msg.hidden = false; } }

  async function loadPlans() {
    const box = document.getElementById('plansTable'); if (!box) return;
    try {
      const d = await api('/subscription/plans');
      box.innerHTML = d.plans.length ? `<div class="tw"><table><thead><tr><th>نام طرح</th><th>سطح</th><th>مخاطب</th><th>دوره</th><th>مبلغ</th><th>حد جایگاه</th><th>وضعیت</th><th>عملیات</th></tr></thead><tbody>${d.plans.map(p => `<tr><td>${esc(p.name)}</td><td>${tier(p.tier_code)}</td><td>${p.account_type === 'station' ? 'جایگاه' : 'شرکت'}</td><td>${p.billing_cycle === 'yearly' ? 'سالانه' : 'ماهانه'}</td><td>${money(p.price_amount,p.currency)}</td><td>${Number(p.station_limit || 1)}</td><td>${p.is_active ? 'فعال' : 'غیرفعال'}</td><td><button class="btn btn-soft btn-sm" data-toggle-plan="${p.id}" data-active="${p.is_active ? '1' : '0'}">${p.is_active ? 'غیرفعال‌سازی' : 'فعال‌سازی'}</button></td></tr>`).join('')}</tbody></table></div>` : '<p>هنوز طرحی تعریف نشده است.</p>';
      refreshCodePlans(d.plans);
    } catch (e) { box.textContent = e.message; }
  }

  async function loadSubscriptions() {
    const box = document.getElementById('subscriptionsTable'); if (!box) return;
    try {
      const d = await api('/subscriptions');
      box.innerHTML = d.subscriptions.length ? `<div class="tw"><table><thead><tr><th>حساب</th><th>نوع حساب</th><th>طرح</th><th>سطح</th><th>شروع</th><th>پایان</th><th>وضعیت</th><th>عملیات</th></tr></thead><tbody>${d.subscriptions.map(s => `<tr><td>${esc(s.account_name || s.account_id)}</td><td>${s.account_type === 'station' ? 'جایگاه' : 'شرکت'}</td><td>${esc(s.plan_name)}</td><td>${tier(s.tier_code)}</td><td>${faDate(s.start_date)}</td><td>${faDate(s.end_date)}</td><td>${status(s.status)}</td><td>${s.status === 'ACTIVE' ? `<button class="btn btn-soft btn-sm" data-deactivate-sub="${s.id}">غیرفعال‌سازی</button>` : `<button class="btn btn-yellow btn-sm" data-activate-sub="${s.id}">فعال‌سازی</button>`}</td></tr>`).join('')}</tbody></table></div>` : '<p>هنوز اشتراکی ثبت نشده است.</p>';
    } catch (e) { box.textContent = e.message; }
  }

  async function loadCodes() {
    const box = document.getElementById('subscriptionCodesTable'); if (!box) return;
    try {
      const d = await api('/admin/subscription-codes');
      box.innerHTML = d.codes.length ? `<div class="tw"><table><thead><tr><th>شناسه/پیشوند</th><th>حساب</th><th>طرح</th><th>انقضا</th><th>وضعیت</th><th>عملیات</th></tr></thead><tbody>${d.codes.map(c => `<tr><td>#${c.id} · ${esc(c.code_prefix)}…</td><td>${esc(c.account_name || c.account_id)}</td><td>${esc(c.plan_name)} (${tier(c.tier_code)})</td><td>${faDate(c.expires_at)}</td><td>${c.redeemed_at ? 'استفاده‌شده' : (c.is_active ? 'فعال' : 'باطل‌شده')}</td><td>${c.is_active && !c.redeemed_at ? `<button class="btn btn-soft btn-sm" data-revoke-code="${c.id}">ابطال کد</button>` : '—'}</td></tr>`).join('')}</tbody></table></div>` : '<p>هنوز کدی صادر نشده است.</p>';
    } catch (e) { box.textContent = e.message; }
  }

  async function loadPayments() {
    const box = document.getElementById('invoicesTable'); if (!box) return;
    try {
      const d = await api('/invoices');
      box.innerHTML = d.invoices.length ? `<div class="tw"><table><thead><tr><th>شماره فاکتور</th><th>حساب</th><th>طرح</th><th>مبلغ</th><th>سررسید</th><th>وضعیت</th><th>روش/شناسه پرداخت</th><th>عملیات</th></tr></thead><tbody>${d.invoices.map(i => `<tr><td>${esc(i.invoice_number)}</td><td>${esc(i.account_name || i.account_id)}</td><td>${esc(i.plan_name)}</td><td>${money(i.amount,i.currency)}</td><td>${faDate(i.due_date)}</td><td>${status(i.status)}</td><td>${i.status === 'PAID' ? `${i.payment_method === 'zarinpal_sandbox' ? 'زرین‌پال آزمایشی' : i.payment_method === 'zarinpal' ? 'زرین‌پال' : 'پرداخت دستی'}${i.payment_reference ? ` · ${esc(i.payment_reference)}` : ''}` : '—'}</td><td>${i.status === 'UNPAID' ? `<button class="btn btn-yellow btn-sm" data-mark-paid="${i.id}">ثبت پرداخت دستی</button>` : '—'}</td></tr>`).join('')}</tbody></table></div>` : '<p>صورتحسابی ثبت نشده است.</p>';
    } catch (e) { box.textContent = e.message; }
  }

  let accounts = { stations: [], service_companies: [] };
  let loadedPlans = [];
  async function loadCodeAccounts() {
    const form = document.getElementById('subscriptionCodeForm'); if (!form) return;
    try {
      accounts = await api('/admin/subscriptions/accounts');
      refreshCodeAccounts();
    } catch (e) { notice(e.message, true); }
  }
  function refreshCodeAccounts() {
    const type = document.getElementById('codeAccountType');
    const target = document.getElementById('codeAccountId');
    if (!type || !target) return;
    const list = type.value === 'station' ? accounts.stations : accounts.service_companies;
    target.innerHTML = list.map(a => `<option value="${esc(a.account_id)}">${esc(a.name)} (${esc(a.account_id)})</option>`).join('');
  }
  function refreshCodePlans(plans = loadedPlans) {
    loadedPlans = plans;
    const type = document.getElementById('codeAccountType');
    const target = document.getElementById('codePlanId');
    if (!type || !target) return;
    const list = plans.filter(p => p.account_type === type.value && p.is_active);
    target.innerHTML = !list.length ? '<option value="">ابتدا برای این نوع حساب طرح تعریف کنید</option>' : list.map(p => `<option value="${p.id}">${esc(p.name)} — ${tier(p.tier_code)} — ${money(p.price_amount,p.currency)}</option>`).join('');
  }

  const form = document.getElementById('planForm');
  if (form) form.addEventListener('submit', async e => {
    e.preventDefault();
    const f = new FormData(form);
    const payload = { name:f.get('name'), account_type:f.get('account_type'), billing_cycle:f.get('billing_cycle'), duration_days:Number(f.get('duration_days')), price_amount:Number(f.get('price_amount')), currency:f.get('currency') || 'IRR', description:f.get('description'), is_active:true, tier_code:f.get('tier_code') || 'free', station_limit:Number(f.get('station_limit') || 1) };
    try { await api('/subscription/plans', { method:'POST', body:JSON.stringify(payload) }); form.reset(); notice('طرح جدید با موفقیت منتشر شد.'); await loadPlans(); }
    catch (err) { notice(err.message, true); }
  });

  document.getElementById('codeAccountType')?.addEventListener('change', () => { refreshCodeAccounts(); refreshCodePlans(); });
  document.getElementById('subscriptionCodeForm')?.addEventListener('submit', async e => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const payload = { account_type:f.get('account_type'), account_id:f.get('account_id'), plan_id:Number(f.get('plan_id')), expires_in_days:Number(f.get('expires_in_days')) };
    try {
      const d = await api('/admin/subscription-codes', { method:'POST', body:JSON.stringify(payload) });
      const box = document.getElementById('generatedCode');
      box.innerHTML = `<b>${esc(d.message)}</b><p>کد: <strong dir="ltr" style="font-size:1.25rem;letter-spacing:1px">${esc(d.code)}</strong></p><p>طرح: ${esc(d.plan_name)} (${tier(d.tier_code)})</p><p>انقضا: ${faDate(d.expires_at)}</p><p>این کد را همین حالا کپی و به کاربر تحویل دهید؛ بعداً قابل بازیابی نیست.</p><button type="button" class="btn btn-paper btn-sm" id="copyGeneratedCode">کپی کد</button>`;
      box.dataset.code = d.code; box.hidden = false;
      document.getElementById('copyGeneratedCode')?.addEventListener('click', async () => { try { await navigator.clipboard.writeText(d.code); notice('کد کپی شد.'); } catch { notice('کپی خودکار ممکن نیست؛ کد را دستی انتخاب و کپی کنید.', true); } });
      notice('کد فعال‌سازی ساخته شد.');
    } catch (err) { notice(err.message, true); }
  });

  document.addEventListener('click', async e => {
    const t = e.target.closest('[data-toggle-plan]');
    if (t) { try { await api(`/subscription/plans/${t.dataset.togglePlan}`, { method:'PUT', body:JSON.stringify({ is_active:t.dataset.active !== '1' }) }); notice('وضعیت طرح تغییر کرد.'); await loadPlans(); } catch (err) { notice(err.message, true); } }
    const paid = e.target.closest('[data-mark-paid]');
    if (paid) { const reference = prompt('شماره پیگیری/رسید پرداخت را وارد کنید (در صورت نبود، خالی بگذارید):'); if (reference === null) return; try { await api(`/invoices/${paid.dataset.markPaid}/mark-paid`, { method:'PATCH', body:JSON.stringify({ payment_method:'manual', reference:reference.trim() || null, notes:'تأیید دستی توسط مدیر سامانه' }) }); notice('پرداخت دستی ثبت شد.'); await loadPayments(); await loadSubscriptions(); } catch (err) { notice(err.message, true); } }
    const cancel = e.target.closest('[data-cancel-sub]');
    if (cancel) { const reason = prompt('دلیل لغو اشتراک (اختیاری):'); if (reason === null) return; try { await api(`/subscriptions/${cancel.dataset.cancelSub}/cancel`, { method:'PATCH', body:JSON.stringify({ reason:reason.trim() || null }) }); notice('اشتراک لغو شد.'); await loadSubscriptions(); await loadPayments(); } catch (err) { notice(err.message, true); } }
    const activate = e.target.closest('[data-activate-sub]');
    if (activate) { const notes = prompt('توضیح فعال‌سازی دستی (اختیاری):') ?? null; if (notes === null) return; try { await api(`/admin/subscriptions/${activate.dataset.activateSub}/activate`, { method:'PATCH', body:JSON.stringify({ notes }) }); notice('اشتراک فعال شد.'); await loadSubscriptions(); await loadPayments(); } catch (err) { notice(err.message, true); } }
    const revoke = e.target.closest('[data-revoke-code]');
    if (revoke) { if (!confirm('این کد فعال‌سازی باطل شود؟')) return; try { await api(`/admin/subscription-codes/${revoke.dataset.revokeCode}/revoke`, { method:'PATCH', body:JSON.stringify({}) }); notice('کد باطل شد.'); await loadCodes(); } catch (err) { notice(err.message, true); } }
    const deactivate = e.target.closest('[data-deactivate-sub]');
    if (deactivate) { const notes = prompt('دلیل غیرفعال‌سازی اشتراک:'); if (notes === null) return; try { await api(`/admin/subscriptions/${deactivate.dataset.deactivateSub}/deactivate`, { method:'PATCH', body:JSON.stringify({ notes }) }); notice('اشتراک غیرفعال شد.'); await loadSubscriptions(); } catch (err) { notice(err.message, true); } }
  });

  loadPlans(); loadSubscriptions(); loadPayments(); loadCodeAccounts(); loadCodes();
})();
