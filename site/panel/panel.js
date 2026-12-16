document.addEventListener('DOMContentLoaded', () => {
  // ۱. هایلایت خودکار لینک فعال در سایدبار
  const currentPage = window.location.pathname.split('/').pop() || 'dashboard.html';
  document.querySelectorAll('.nav-menu .nav-item').forEach((item) => {
    const link = item.querySelector('a');
    if (!link) return;
    const hrefPage = link.getAttribute('href').split('/').pop();
    item.classList.toggle('active', hrefPage === currentPage);
  });

  // ۲. نمایش اطلاعات کاربر واردشده در سایدبار
  const savedUser = JSON.parse(localStorage.getItem('sookhtyar_user') || 'null');
  if (savedUser) {
    const nameEl = document.querySelector('.profile-text h4');
    const roleEl = document.querySelector('.profile-text span');
    const badgeEl = document.querySelector('.online-badge');

    if (nameEl && savedUser.name) nameEl.textContent = savedUser.name;
    if (roleEl && savedUser.role) roleEl.textContent = savedUser.role;
    if (badgeEl && savedUser.org) {
      badgeEl.innerHTML = `<span class="online-dot"></span> ${savedUser.org} - آنلاین`;
    }
  }

  // ۳. فیلتر سریع جدول‌ها با باکس جستجوی بالا
  const searchInput = document.querySelector('.search-box input');
  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      const q = e.target.value.trim().toLowerCase();
      document.querySelectorAll('tbody tr').forEach((row) => {
        row.style.display = row.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
  }
});

function logoutUser() {
  localStorage.removeItem('sookhtyar_user');
  window.location.href = '../login.html';
}
window.addEventListener('beforeunload', () => {
  console.log('Leaving from:', location.href);
});