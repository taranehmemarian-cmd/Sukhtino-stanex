// ابزار مشترک تصویر و تاریخچه تجهیز
(() => {
  const token = () => sessionStorage.getItem('sookhtyar_access_token') || localStorage.getItem('sookhtyar_access_token');
  async function call(url, method = 'GET', body) {
    const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token() }, body: body && JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(typeof d.detail === 'string' ? d.detail : 'خطا در ارتباط با سرور');
    return d;
  }
  window.eqExtra = d => [...d.plans.map(p => `برنامه سرویس | ${p.next_service_date} | ${p.status}`), ...d.changes.map(c => `تغییر | ${c.created_at} | ${c.event}`)];
  window.eqUpload = (id, kind) => {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/jpeg,image/png,image/webp' });
    input.onchange = () => {
      const file = input.files[0];
      if (!file) return;
      if (file.size > 1400000) return alert('حجم تصویر باید کمتر از ۱٫۴ مگابایت باشد.');
      const reader = new FileReader();
      reader.onload = () => call(`/equipment/assets/${id}/images`, 'POST', { kind, data: reader.result }).then(d => alert(d.message), e => alert(e.message));
      reader.readAsDataURL(file);
    };
    input.click();
  };
  window.eqShow = async id => {
    const { images } = await call(`/equipment/assets/${id}/images`);
    if (!images.length) return alert('تصویری ثبت نشده است.');
    const box = document.createElement('div');
    box.style.cssText = 'position:fixed;inset:0;z-index:9999;overflow:auto;background:#000d;padding:20px;text-align:center;color:#fff';
    box.onclick = () => box.remove();
    for (const image of images) {
      const label = document.createElement('p');
      label.textContent = `${{ asset: 'تجهیز', before: 'قبل از تعمیر', after: 'بعد از تعمیر' }[image.kind]} | ${image.created_at}`;
      box.append(label, Object.assign(new Image(), { src: image.data, style: 'max-width:100%' }));
    }
    document.body.append(box);
  };
})();
