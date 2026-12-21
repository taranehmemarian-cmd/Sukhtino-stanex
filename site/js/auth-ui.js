// رفتار فرم‌های ورود، ثبت‌نام و بازیابی رمز (فقط سمت مرورگر؛ اتصال پیامک و ثبت‌نام در مرحلهٔ بک‌اند)
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const toFa = (n) => String(n).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[d]);
  const toEn = (s) => String(s).replace(/[۰-۹]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[٠-٩]/g, (d) => '٠١٢٣٤٥٦٧٨٩'.indexOf(d));
  const PHONE = /^09\d{9}$/;
  const validPhone = (v) => PHONE.test(toEn(v).replace(/\s|-/g, ''));

  // ---- نمایش / پنهان کردن رمز ----
  $$('[data-eye]').forEach((btn) => {
    const input = $('input', btn.closest('.pw'));
    btn.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.classList.toggle('on', show);
      btn.setAttribute('aria-pressed', show);
      btn.setAttribute('aria-label', show ? 'پنهان کردن رمز عبور' : 'نمایش رمز عبور');
    });
  });

  // ---- تب‌ها ----
  $$('[data-tabs]').forEach((box) => {
    const tabs = $$('[data-tab]', box);
    tabs.forEach((t) => t.addEventListener('click', () => {
      tabs.forEach((x) => x.setAttribute('aria-selected', x === t));
      $$('[data-panel]').forEach((p) => { p.hidden = p.dataset.panel !== t.dataset.tab; });
    }));
  });

  // ---- قوانین رمز عبور (هر چهار مورد باید برقرار باشد) ----
  const RULES = {
    len: (v) => v.length >= 8,
    upper: (v) => /[A-Z]/.test(v),
    num: (v) => /\d/.test(v),
    sym: (v) => /[^A-Za-z0-9\s]/.test(v),
  };
  function bindRules(input, onChange) {
    const wrap = input.closest('[data-pwbox]');
    const items = $$('[data-rule]', wrap);
    const meter = $('.meter', wrap);
    const run = () => {
      let score = 0;
      items.forEach((li) => { const ok = RULES[li.dataset.rule](input.value); li.classList.toggle('ok', ok); if (ok) score++; });
      if (meter) meter.dataset.s = input.value ? score : 0;
      onChange && onChange(score === items.length);
      return score === items.length;
    };
    input.addEventListener('input', run);
    run();
    return run;
  }

  // ---- فیلد کد ۶ رقمی ----
  function bindOtp(root, onChange) {
    const boxes = $$('.otp input', root);
    const code = () => boxes.map((b) => b.value).join('');
    boxes.forEach((b, i) => {
      b.addEventListener('input', () => {
        b.value = toEn(b.value).replace(/\D/g, '').slice(-1);
        if (b.value && boxes[i + 1]) boxes[i + 1].focus();
        onChange(code().length === boxes.length);
      });
      b.addEventListener('keydown', (e) => { if (e.key === 'Backspace' && !b.value && boxes[i - 1]) boxes[i - 1].focus(); });
      b.addEventListener('paste', (e) => {
        const t = toEn(e.clipboardData.getData('text')).replace(/\D/g, '').slice(0, boxes.length);
        if (!t) return;
        e.preventDefault();
        [...t].forEach((c, k) => { boxes[k].value = c; });
        (boxes[t.length] || boxes[boxes.length - 1]).focus();
        onChange(t.length === boxes.length);
      });
    });
    return { focus: () => boxes[0].focus(), clear: () => { boxes.forEach((b) => (b.value = '')); onChange(false); } };
  }

  // ---- مراحل «شماره تلفن ← کد پیامکی» (مشترک بین ورود و فراموشی رمز) ----
  let timerId;
  async function api(path, body) {
    const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const data = await response.json().catch(()=>({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'ارتباط با سرور ناموفق بود.');
    return data;
  }
  function bindOtpFlow(root, cb = {}) {
    const phone = $('[data-phone]', root), s1 = $('[data-s1]', root), s2 = $('[data-s2]', root);
    const send = $('[data-send]', root), verify = $('[data-verify]', root);
    const resend = $('[data-resend]', root), timer = $('[data-timer]', root), err = $('[data-phone-err]', root);
    const otp = bindOtp(root, (full) => { verify.disabled = !full; });
    const readCode = () => $$('.otp input', root).map((b) => b.value).join('');
    const showError = (message) => { err.textContent = message || ''; };
    const tick = (sec) => {
      clearInterval(timerId); resend.disabled = true;
      const draw = () => { timer.textContent = toFa(String(Math.floor(sec / 60)).padStart(2, '0') + ':' + String(sec % 60).padStart(2, '0')); };
      draw();
      timerId = setInterval(() => { sec--; draw(); if (sec <= 0) { clearInterval(timerId); resend.disabled = false; } }, 1000);
    };
    const doSend = async () => {
      const normalized = toEn(phone.value).replace(/\s|-/g, '');
      if (!validPhone(normalized)) { showError('شمارهٔ همراه را به‌صورت ۰۹۱۲۳۴۵۶۷۸۹ وارد کنید.'); phone.setAttribute('aria-invalid', 'true'); phone.focus(); return; }
      send.disabled = true; resend.disabled = true; showError('');
      try {
        const data = await api('/auth/otp/request', {phone:normalized, purpose: cb.purpose || 'login'});
        $('[data-phone-show]', root).textContent = toFa(normalized);
        if (data.development_code) showError('کد آزمایشی: ' + toFa(data.development_code));
        phone.removeAttribute('aria-invalid'); s1.hidden = true; s2.hidden = false; otp.clear(); otp.focus(); tick(120);
        cb.onSent && cb.onSent(normalized, data);
      } catch (e) { showError(e.message); }
      finally { send.disabled = false; }
    };
    send.addEventListener('click', doSend);
    phone.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); doSend(); } });
    resend.addEventListener('click', doSend);
    $('[data-change]', root).addEventListener('click', () => { clearInterval(timerId); s2.hidden = true; s1.hidden = false; showError(''); phone.focus(); cb.onBack && cb.onBack(); });
    verify.addEventListener('click', async () => {
      const normalized = toEn(phone.value).replace(/\s|-/g, '');
      const code = readCode();
      verify.disabled = true; showError('');
      try { await (cb.onVerified && cb.onVerified(normalized, code)); }
      catch (e) { showError(e.message); verify.disabled = false; }
    });
  }

  const smsRoot = $('[data-sms]');
  if (smsRoot) bindOtpFlow(smsRoot, { onVerified: async (phone, code) => {
    const data = await api('/auth/otp/verify', {phone, code});
    sessionStorage.setItem('sookhtyar_access_token', data.access_token);
    sessionStorage.setItem('sookhtyar_user', JSON.stringify(data.user));
    const u = data.user;
    const target = u.role === 'station_manager' ? 'panel' : u.role === 'station_operator' ? 'operator' :
      u.role === 'technician' ? 'technician' : (u.is_platform_admin ? 'admin' : 'company');
    location.href = target + '/dashboard.html';
  }});

  const fg = $('[data-forgot]');
  if (fg) {
    const steps = $$('.stepper span', fg);
    const mark = (n) => steps.forEach((s, i) => { s.classList.toggle('on', i === n); s.classList.toggle('done', i < n); });
    let resetPhone = '', resetCode = '';
    mark(0);
    bindOtpFlow($('[data-flow]', fg), {
      purpose: 'password_reset',
      onSent: () => mark(1), onBack: () => mark(0),
      onVerified: async (phone, code) => {
        await api('/auth/otp/verify', {phone, code, purpose:'password_reset'});
        resetPhone = phone; resetCode = code;
        $('[data-flow]', fg).hidden = true; $('[data-newpw]', fg).hidden = false; mark(2);
      },
    });
    const pw = $('[data-newpw] input[type=password]', fg), ok = $('[data-newpw] [data-submit]', fg);
    bindRules(pw, (all) => { ok.disabled = !all; });
    ok.addEventListener('click', async () => {
      ok.disabled = true;
      try {
        const result = await api('/auth/password-reset', {phone:resetPhone, code:resetCode, new_password:pw.value});
        $('[data-newpw]', fg).hidden = true; $('[data-done]', fg).hidden = false;
        steps.forEach((s) => { s.className = 'done'; });
      } catch (e) {
        const note = $('[data-newpw] .note', fg);
        if (note) { note.textContent = e.message; note.classList.remove('ok'); }
        ok.disabled = false;
      }
    });
  }

  // ---- صفحهٔ ثبت‌نام ----
  const reg = $('#registerForm');
  if (reg) {
    const V = {
      name: (v) => (v.trim().length >= 3 && v.trim().includes(' ') ? '' : 'نام و نام خانوادگی را کامل وارد کنید.'),
      user: (v) => (/^[A-Za-z][A-Za-z0-9_.]{2,}$/.test(v) ? '' : 'حداقل ۳ نویسه؛ با حرف انگلیسی شروع شود (حرف، عدد، _ و .).'),
      phone: (v) => (validPhone(v) ? '' : 'شمارهٔ همراه را به‌صورت ۰۹۱۲۳۴۵۶۷۸۹ وارد کنید.'),
      org: (v) => (v.trim().length >= 2 ? '' : 'نام سازمان را وارد کنید.'),
    };
    const submit = $('[data-submit]', reg), pw = $('input[name=pass]', reg);
    let pwOk = false;
    const fields = $$('[data-v]', reg), touched = new Set();
    const show = (el) => {
      const msg = V[el.dataset.v](el.value);
      $('.err', el.closest('.field')).textContent = touched.has(el) ? msg : '';
      el.setAttribute('aria-invalid', touched.has(el) && msg ? 'true' : 'false');
      return !msg;
    };
    const update = () => {
      const all = fields.map((el) => !V[el.dataset.v](el.value)).every(Boolean);
      const role = !!$('input[name=role]:checked', reg);
      submit.disabled = !(all && role && pwOk);
    };
    fields.forEach((el) => {
      el.addEventListener('blur', () => { touched.add(el); show(el); update(); });
      el.addEventListener('input', () => { if (touched.has(el)) show(el); update(); });
    });
    $$('input[name=role]', reg).forEach((r) => r.addEventListener('change', update));
    bindRules(pw, (ok) => { pwOk = ok; update(); });
    update();
    reg.addEventListener('submit', (e) => {
      e.preventDefault();
      fields.forEach((el) => touched.add(el));
      if (!fields.map(show).every(Boolean) || !pwOk || !$('input[name=role]:checked', reg)) { update(); return; }
      location.href = 'register-thanks.html';
    });
  }
})();
