// منوی موبایل + مشخص کردن صفحهٔ فعال
const toggle = document.querySelector('.nav-toggle');
const menu = document.getElementById('nav-menu');
if (toggle && menu) {
  toggle.addEventListener('click', () => {
    toggle.setAttribute('aria-expanded', menu.classList.toggle('open'));
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && menu.classList.contains('open')) {
      menu.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
    }
  });
}
const here = location.pathname.split('/').pop() || 'index.html';
document.querySelectorAll('.nav-links a').forEach((a) => {
  if (a.getAttribute('href') === here) a.setAttribute('aria-current', 'page');
});

// فرم‌های نمونه: بعد از ارسال به صفحهٔ مقصد می‌روند (بعداً به API وصل می‌شوند)
document.querySelectorAll('form[data-go]').forEach((f) => {
  f.addEventListener('submit', (e) => { e.preventDefault(); location.href = f.dataset.go; });
});


// فرم تماس با ما → ثبت در سرور و ارسال برای مدیر سامانه
const contactForm = document.getElementById('contact-form');
if (contactForm) {
  contactForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const note = document.getElementById('contact-form-notice');
    const button = contactForm.querySelector('button[type="submit"]');
    button.disabled = true;
    note.textContent = 'در حال ارسال…';
    try {
      const response = await fetch('/public/contact', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries(new FormData(contactForm)))
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'اطلاعات فرم را بررسی کنید.');
      contactForm.reset();
      note.textContent = result.message;
    } catch (error) {
      note.textContent = error.message || 'ارتباط با سرور برقرار نشد.';
    } finally {
      button.disabled = false;
    }
  });
}

// اتصال فرم ورود سایت عمومی به API احراز هویت موجود در سوخت‌یار
const authLoginForm = document.querySelector('[data-auth-login]');
if (authLoginForm) {
  authLoginForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = authLoginForm.querySelector('button[type="submit"]');
    const errorBox = document.getElementById('auth-error');
    const username = authLoginForm.elements.user.value.trim();
    const password = authLoginForm.elements.pass.value;
    const originalLabel = submitButton.textContent;

    errorBox.textContent = '';
    submitButton.disabled = true;
    submitButton.textContent = 'در حال ورود...';

    try {
      const response = await fetch('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(typeof result.detail === 'string'
          ? result.detail
          : 'نام کاربری یا رمز عبور صحیح نیست.');
      }

      const token = result.access_token || result.token;
      if (!token) throw new Error('توکن ورود از سرور دریافت نشد.');

      sessionStorage.setItem('sookhtyar_access_token', token);
      window.location.assign('/app');
    } catch (error) {
      errorBox.textContent = error.message || 'ورود ناموفق بود. دوباره تلاش کنید.';
      submitButton.disabled = false;
      submitButton.textContent = originalLabel;
    }
  });
}
