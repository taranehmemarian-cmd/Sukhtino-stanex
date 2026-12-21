(() => {
  const form = document.querySelector('[data-membership-form]');
  if (!form) return;
  const message = document.getElementById('registerMessage');
  const type = form.elements.request_type;
  const stationField = document.getElementById('stationIdField');
  const companyField = document.getElementById('nationalIdField');
  const showMessage = (text, error = false) => {
    message.textContent = text;
    message.dataset.state = error ? 'error' : 'success';
  };
  const syncFields = () => {
    const station = type.value === 'station';
    stationField.hidden = !station;
    companyField.hidden = station;
    form.elements.station_id.required = station;
  };
  type.addEventListener('change', syncFields);
  syncFields();
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    showMessage('در حال ثبت درخواست…');
    const data = Object.fromEntries(new FormData(form).entries());
    if (!data.national_id) delete data.national_id;
    if (!data.station_id) delete data.station_id;
    try {
      const response = await fetch('/membership-requests', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'ثبت درخواست انجام نشد.');
      form.reset(); syncFields();
      showMessage(result.message || 'درخواست شما ثبت شد.');
    } catch (error) {
      showMessage(error.message || 'ارتباط با سرور برقرار نشد.', true);
    } finally { button.disabled = false; }
  });
})();
