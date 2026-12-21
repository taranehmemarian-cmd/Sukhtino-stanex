(() => {
  const token = () => sessionStorage.getItem('sookhtyar_access_token');
  const fa = (n) => new Intl.NumberFormat('fa-IR').format(Number(n || 0));
  const request = async (url, options = {}) => {
    const response = await fetch(url, { ...options, headers: {
      Authorization: `Bearer ${token()}`, ...(options.headers || {})
    }});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'خطا در دریافت اطلاعات');
    return data;
  };
  const dashboard = document.querySelector('[data-admin-dashboard]');
  if (dashboard) {
    request('/admin/overview').then((data) => {
      const values = {
        companies: data.companies, stations: data.stations, users: data.users,
        active_subscriptions: data.active_subscriptions
      };
      Object.entries(values).forEach(([key, value]) => {
        const target = dashboard.querySelector(`[data-stat="${key}"]`);
        if (target) target.textContent = fa(value);
      });
      const open = dashboard.querySelector('[data-open-faults]');
      if (open && data.open_faults !== undefined) open.textContent = fa(data.open_faults);
      const pending = dashboard.querySelector('[data-pending-memberships]');
      if (pending && data.pending_memberships !== undefined) pending.textContent = fa(data.pending_memberships);
    }).catch((error) => {
      const status = dashboard.querySelector('[data-admin-error]');
      if (status) { status.hidden = false; status.textContent = error.message; }
    });
  }

  const list = document.querySelector('[data-membership-requests]');
  if (list) {
    const body = list.querySelector('tbody');
    const status = document.getElementById('requestStatus');
    const load = async () => {
      body.innerHTML = '<tr><td colspan="7">در حال دریافت اطلاعات…</td></tr>';
      try {
        const data = await request('/admin/membership-requests?status=PENDING');
        if (!data.requests.length) { body.innerHTML = '<tr><td colspan="7">درخواست در انتظاری وجود ندارد.</td></tr>'; return; }
        body.innerHTML = data.requests.map((item) => `<tr>
          <td>${escapeHtml(item.organization_name)}</td><td>${item.request_type === 'station' ? 'جایگاه' : 'شرکت خدماتی'}</td>
          <td>${escapeHtml(item.full_name)}</td><td>${escapeHtml(item.username)}</td>
          <td>${escapeHtml(item.phone)}</td><td>${new Date(item.created_at).toLocaleString('fa-IR')}</td>
          <td><button type="button" data-approve="${item.id}">تأیید</button> <button type="button" data-reject="${item.id}">رد</button></td>
        </tr>`).join('');
      } catch (error) { body.innerHTML = `<tr><td colspan="7">${escapeHtml(error.message)}</td></tr>`; }
    };
    const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    list.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-approve], [data-reject]');
      if (!button) return;
      const reject = button.hasAttribute('data-reject');
      const reason = reject ? prompt('دلیل رد درخواست را وارد کنید:') : (prompt('توضیح (اختیاری):') || '');
      if (reject && (!reason || reason.trim().length < 3)) return;
      button.disabled = true;
      try {
        await request(`/admin/membership-requests/${button.dataset.approve || button.dataset.reject}/review`, {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({decision: reject ? 'reject' : 'approve', reason})
        });
        status.textContent = reject ? 'درخواست رد شد.' : 'درخواست تأیید و حساب ایجاد شد.';
        await load();
      } catch (error) { status.textContent = error.message; button.disabled = false; }
    });
    load();
  }

  const usersTable = document.querySelector('[data-admin-users]');
  if (usersTable) {
    const body = usersTable.querySelector('tbody');
    request('/admin/users').then((data) => {
      if (!data.users.length) { body.innerHTML = '<tr><td colspan="6">کاربری ثبت نشده است.</td></tr>'; return; }
      const escape = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      body.innerHTML = data.users.map((u) => `<tr><td>${escape(u.full_name)}</td><td>${escape(u.username)}</td><td>${u.is_platform_admin ? 'مدیر کل' : escape(u.role)}</td><td>${escape(u.company_name || '—')}</td><td>${u.is_active ? 'فعال' : 'غیرفعال'}</td><td><button type="button" data-user-id="${u.id}" data-active="${u.is_active ? '0' : '1'}">${u.is_active ? 'غیرفعال‌سازی' : 'فعال‌سازی'}</button></td></tr>`).join('');
    }).catch((error) => { body.innerHTML = `<tr><td colspan="6">${error.message}</td></tr>`; });
    usersTable.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-user-id]'); if (!button) return;
      button.disabled = true;
      try {
        await request(`/admin/users/${button.dataset.userId}/active?is_active=${button.dataset.active}`, {method:'PATCH'});
        location.reload();
      } catch (error) { alert(error.message); button.disabled = false; }
    });
  }

  const exportForm = document.querySelector('[data-report-export]');
  if (exportForm) exportForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const params = new URLSearchParams(new FormData(exportForm));
    const format = params.get('format') || 'csv'; params.delete('format');
    const query = params.toString();
    location.href = `/reports/export?format=${encodeURIComponent(format)}${query ? '&' + query : ''}`;
  });
})();

// فهرست زنده جایگاه‌ها برای مدیر کل؛ داده‌ها از API و دیتابیس خوانده می‌شوند.
(() => {
  const root = document.querySelector('[data-admin-stations]');
  if (!root) return;
  const body = document.getElementById('adminStationsBody');
  const total = document.getElementById('stationTotal');
  const status = document.getElementById('stationStatus');
  const search = document.getElementById('stationSearch');
  const refresh = root.querySelector('[data-stations-refresh]');
  let stations = [];
  const escape = (value) => String(value ?? '—').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
  const fa = (value) => new Intl.NumberFormat('fa-IR').format(Number(value || 0));

  const normalizeSearch = (value) => String(value ?? '')
    .toLocaleLowerCase('fa')
    .replace(/[يى]/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/[۰-۹]/g, (digit) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, (digit) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[\u200c\u200e\u200f]/g, ' ')
    .replace(/[ـ]/g, '')
    .replace(/\s+/g, ' ')
    .trim();

  const render = () => {
    const q = normalizeSearch(search.value);
    const terms = q.split(' ').filter(Boolean);

    const rows = stations.filter((s) => {
      const searchableText = normalizeSearch([
        s.station_id,
        s.station_name,
        s.city_or_district,
        s.county,
        s.address_or_location_code
      ].join(' '));

      return terms.every((term) => searchableText.includes(term));
    });

    total.textContent = `${fa(rows.length)} از ${fa(stations.length)}`;
    if (!rows.length) {
      body.innerHTML = `<tr><td colspan="8">${stations.length ? 'جایگاهی با این عبارت پیدا نشد.' : 'جایگاهی برای نمایش وجود ندارد.'}</td></tr>`;
      return;
    }
    body.innerHTML = rows.map((s, index) => `<tr>
      <td>${fa(index + 1)}</td><td dir="ltr">${escape(s.station_id)}</td>
      <td>${escape(s.station_name)}</td><td>${escape(s.city_or_district || s.county)}</td>
      <td>${escape(s.fuel_types)}</td><td>${escape(s.service_company_name || 'بدون قرارداد فعال')}</td>
      <td dir="ltr">${escape(s.phone || '—')}</td>
      <td><span class="bdg ${s.is_active ? 'g' : 'r'}">${s.is_active ? 'فعال' : 'غیرفعال'}</span></td>
    </tr>`).join('');
  };
  const load = async () => {
    refresh.disabled = true;
    status.textContent = 'در حال دریافت اطلاعات از پایگاه داده…';
    body.innerHTML = '<tr><td colspan="8">در حال بارگذاری…</td></tr>';
    try {
      const response = await fetch('/stations', {headers: {Authorization: `Bearer ${sessionStorage.getItem('sookhtyar_access_token') || ''}`}});
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'دریافت فهرست جایگاه‌ها ناموفق بود.');
      stations = Array.isArray(data.stations) ? data.stations : [];
      status.textContent = `فهرست از پایگاه داده دریافت شد؛ ${fa(data.total ?? stations.length)} جایگاه.`;
      render();
    } catch (error) {
      stations = [];
      total.textContent = '—';
      status.textContent = error.message;
      body.innerHTML = `<tr><td colspan="8">${escape(error.message)}</td></tr>`;
    } finally { refresh.disabled = false; }
  };
  search.addEventListener('input', render);
  refresh.addEventListener('click', load);
  load();
})();
