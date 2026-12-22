(() => {
  const form = document.querySelector('[data-membership-form]');
  if (!form) return;

  const message = document.getElementById('registerMessage');
  const role = form.elements.role;
  const companyField = document.getElementById('companyNameField');
  const stationField = document.getElementById('stationNameField');
  const nationalIdField = document.getElementById('nationalIdField');
  const stationIdField = document.getElementById('stationIdField');
  const specialtiesField = document.getElementById('specialtiesField');
  const submitButton = form.querySelector('button[type="submit"]');
  const password = form.elements.password;

  const showMessage = (text, error = false) => {
    if (!message) return;
    message.textContent = text;
    message.dataset.state = error ? 'error' : 'success';
  };

  const setField = (container, name, visible, required) => {
    if (!container) return;
    container.hidden = !visible;
    const field = form.elements[name];
    if (field) {
      field.required = Boolean(visible && required);
      if (!visible) field.value = '';
    }
  };

  const syncFields = () => {
    const selected = role.value;
    const isCompany = selected === 'service_manager';
    const isStationManager = selected === 'station_manager';
    const isOperator = selected === 'station_operator';
    const isTechnician = selected === 'technician';

    setField(companyField, 'company_name', isCompany || isTechnician, isCompany);
    setField(stationField, 'station_name', isStationManager || isOperator || isTechnician,
      isStationManager || isOperator);
    setField(nationalIdField, 'national_id', isCompany, false);
    setField(stationIdField, 'station_id', isStationManager || isOperator, false);
    setField(specialtiesField, 'specialties', isTechnician, isTechnician);
  };

  role.addEventListener('change', syncFields);
  syncFields();

  const passwordIsStrong = (value) => value.length >= 8 &&
    /[A-Z]/.test(value) && /[0-9]/.test(value) &&
    /[!@#$%^&*(),.?":{}|<>_+=-]/.test(value);

  if (password && submitButton && !document.getElementById('reg-len')) {
    submitButton.disabled = !passwordIsStrong(password.value);
    password.addEventListener('input', () => {
      submitButton.disabled = !passwordIsStrong(password.value);
    });
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;

    const selected = role.value;
    const data = Object.fromEntries(new FormData(form).entries());
    data.specialties = selected === 'technician'
      ? String(data.specialties || '').split(/[,،]/).map(item => item.trim()).filter(Boolean)
      : [];

    ['phone', 'username'].forEach((key) => {
      data[key] = String(data[key] || '').trim().replace(/[۰-۹٠-٩]/g, (d) => d.charCodeAt(0) & 15);
    });
    if (selected !== 'service_manager') delete data.national_id;
    if (!['service_manager', 'technician'].includes(selected)) delete data.company_name;
    if (!['station_manager', 'station_operator'].includes(selected)) {
      delete data.station_id;
    }
    if (!['station_manager', 'station_operator', 'technician'].includes(selected)) {
      delete data.station_name;
    }

    submitButton.disabled = true;
    showMessage('در حال ایجاد حساب کاربری…');

    try {
      const response = await fetch('/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = Array.isArray(result.detail)
          ? result.detail.map(item => item.msg).join('، ')
          : result.detail;
        throw new Error(detail || 'ثبت‌نام انجام نشد.');
      }

      sessionStorage.setItem('sookhtyar_access_token', result.access_token);
      sessionStorage.setItem('sookhtyar_user', JSON.stringify(result.user));

      showMessage(result.message || 'حساب ساخته شد؛ در حال ورود به پنل…');
      const panelByRole = {
        service_manager: '/site/company/dashboard.html',
        station_manager: '/site/panel/dashboard.html',
        station_operator: '/site/operator/dashboard.html',
        technician: '/site/technician/dashboard.html'
      };
      setTimeout(() => {
        window.location.replace(panelByRole[result.user.role] || '/site/index.html');
      }, 350);
    } catch (error) {
      showMessage(error.message || 'ارتباط با سرور برقرار نشد.', true);
      submitButton.disabled = !passwordIsStrong(password.value);
    }
  });
})();
