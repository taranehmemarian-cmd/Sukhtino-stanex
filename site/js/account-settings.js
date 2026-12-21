(() => {
  const token = () => sessionStorage.getItem('sookhtyar_access_token');
  const call = async (url, options = {}) => {
    const response = await fetch(url, { ...options, headers: {
      Authorization: `Bearer ${token()}`,
      ...(options.body ? {'Content-Type':'application/json'} : {}),
      ...(options.headers || {})
    }});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'ذخیره اطلاعات انجام نشد.');
    return data;
  };
  const profile = document.querySelector('[data-account-profile]');
  if (profile) {
    call('/auth/me').then((data) => {
      const user = data.user || data;
      if (profile.elements.full_name) profile.elements.full_name.value = user.full_name || '';
      if (profile.elements.username) profile.elements.username.value = user.username || '';
    }).catch((error) => setMessage(profile, error.message, true));
    profile.addEventListener('submit', async (event) => {
      event.preventDefault();
      const button = profile.querySelector('[type="submit"]'); button.disabled = true;
      try {
        const result = await call('/auth/profile', {method:'PUT', body:JSON.stringify({
          full_name:profile.elements.full_name.value.trim(), username:profile.elements.username.value.trim()
        })});
        setMessage(profile, result.message || 'اطلاعات حساب ذخیره شد.');
      } catch (error) { setMessage(profile, error.message, true); }
      finally { button.disabled = false; }
    });
  }
  const company = document.querySelector('[data-company-profile]');
  if (company) {
    call('/service-companies/me').then((data) => {
      ['company_name','phone','email','address'].forEach((key) => { if (company.elements[key]) company.elements[key].value = data[key] || ''; });
    }).catch((error) => setMessage(company,error.message,true));
    company.addEventListener('submit', async (event) => {
      event.preventDefault(); const button=company.querySelector('[type="submit"]');button.disabled=true;
      try {
        const payload=Object.fromEntries(['company_name','phone','email','address'].map(k=>[k,company.elements[k].value.trim()]));
        const result=await call('/service-companies/me',{method:'PUT',body:JSON.stringify(payload)});
        setMessage(company,result.message||'اطلاعات شرکت ذخیره شد.');
      } catch(error){setMessage(company,error.message,true);} finally{button.disabled=false;}
    });
  }
  function setMessage(form,text,error=false){
    let el=form.querySelector('[data-form-message]');
    if(!el){el=document.createElement('p');el.dataset.formMessage='';el.setAttribute('role','status');el.setAttribute('aria-live','polite');form.append(el);}
    el.textContent=text;el.style.color=error?'#b42318':'#16804a';
  }
})();
