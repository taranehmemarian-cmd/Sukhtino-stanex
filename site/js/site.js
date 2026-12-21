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
