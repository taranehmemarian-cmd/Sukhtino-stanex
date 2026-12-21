
(() => {
  const root = document.getElementById('publicPlans');
  if (!root) return;

  const money = (amount, currency) =>
    `${new Intl.NumberFormat('fa-IR').format(Number(amount || 0))} ${currency === 'IRR' ? 'ریال' : currency}`;

  const cycle = (v) => v === 'yearly' ? 'سالانه' : 'ماهانه';

  const type = (v) =>
    v === 'station' ? 'ویژه جایگاه سوخت' : 'ویژه شرکت خدماتی';

  function escapeHtml(v) {
    return String(v ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    }[c]));
  }

  function renderEmpty() {
    root.innerHTML = `
      <article class="${root.closest('.home-pricing') ? 'home-plan-card home-plan-empty' : 'card plan'}">
        <div class="plan-empty-content">
          <h3>تعرفه‌ای متناسب با نیاز مجموعه شما</h3>

          <p>
            سوخت‌یار با ارائه طرح‌های اشتراک متناسب با ابعاد و نیازهای عملیاتی هر مجموعه،
            مسیر مدیریت و پشتیبانی جایگاه‌های سوخت را ساده‌تر می‌کند.
            برای اطلاع از شرایط اشتراک و دریافت پیشنهاد متناسب با مجموعه خود،
            با کارشناسان ما در ارتباط باشید.
          </p>

          <a class="btn btn-yellow btn-sm" href="/site/contact.html">
            دریافت مشاوره و استعلام قیمت
          </a>
        </div>
      </article>
    `;
  }

  function renderPlans(plans) {
    root.innerHTML = plans.map(p => `
      <article class="${root.closest('.home-pricing') ? 'home-plan-card' : 'card plan'}">

        <span class="tag">
          ${type(p.account_type)} · ${cycle(p.billing_cycle)}
        </span>

        <h3>${escapeHtml(p.name)}</h3>

        <div class="price">
          ${Number(p.price_amount) === 0
            ? 'رایگان'
            : money(p.price_amount, p.currency)}
        </div>

        <span class="home-plan-cycle">
          ${cycle(p.billing_cycle)} · ${Number(p.duration_days || 0)} روز
        </span>

        <p>
          ${escapeHtml(p.description || 'دسترسی به امکانات سامانه بر اساس طرح انتخابی.')}
        </p>

        <a class="btn btn-yellow btn-sm" href="/site/register.html">
          ثبت‌نام و درخواست اشتراک
        </a>

      </article>
    `).join('');
  }

  root.setAttribute('aria-busy', 'true');

  fetch('/public/subscription/plans')
    .then(async response => {
      if (!response.ok) {
        throw new Error('دریافت تعرفه‌ها با مشکل مواجه شد.');
      }
      return response.json();
    })
    .then(({ plans = [] }) => {
      if (!plans.length) {
        renderEmpty();
        return;
      }

      renderPlans(plans);
    })
    .catch(error => {
      root.innerHTML = `
        <article class="${root.closest('.home-pricing') ? 'home-plan-card home-plan-empty' : 'card'}">
          <h3>دریافت اطلاعات با مشکل مواجه شد</h3>
          <p>${escapeHtml(error.message)}</p>
          <button class="btn btn-soft btn-sm" onclick="location.reload()">
            تلاش دوباره
          </button>
        </article>
      `;
    })
    .finally(() => {
      root.setAttribute('aria-busy', 'false');
    });

})();
