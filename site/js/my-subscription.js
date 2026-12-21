(() => {
 const token=()=>sessionStorage.getItem('sookhtyar_access_token');
 const headers=()=>({'Authorization':'Bearer '+token(),'Content-Type':'application/json'});
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const money=(n,c)=>`${new Intl.NumberFormat('fa-IR').format(Number(n||0))} ${c==='IRR'?'ریال':c||''}`;
 const state=v=>({ACTIVE:'فعال',PENDING:'در انتظار پرداخت',EXPIRED:'منقضی',CANCELLED:'لغو شده',PAID:'پرداخت شده',UNPAID:'پرداخت نشده',VOID:'باطل'})[v]||v||'نامشخص';
 const statusClass=v=>({ACTIVE:'is-active',PAID:'is-paid',PENDING:'is-pending',UNPAID:'is-unpaid',EXPIRED:'is-expired',CANCELLED:'is-cancelled',VOID:'is-void'})[v]||'';
 const msg=document.getElementById('mySubMsg'); const note=(v,b=false)=>{if(!msg)return;msg.hidden=false;msg.textContent=v;msg.className=b?'subscription-alert is-error':'subscription-alert';};
 async function api(url,opts={}){const r=await fetch(url,{...opts,headers:{...headers(),...(opts.headers||{})}});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||'خطا در دریافت اطلاعات');return d;}
 async function load(){
  try{const d=await api('/subscriptions/me/context');
   const account=document.getElementById('subAccount'), plan=document.getElementById('subPlan');
   account.innerHTML=d.accounts.map(a=>`<option value="${esc(a.account_type)}|${esc(a.account_id)}">${esc(a.name)}</option>`).join('');
   const refreshPlans=()=>{const typ=account.value.split('|')[0];plan.innerHTML=d.plans.filter(p=>p.account_type===typ).map(p=>`<option value="${p.id}">${esc(p.name)} — ${money(p.price_amount,p.currency)} (${p.billing_cycle==='yearly'?'سالانه':'ماهانه'})</option>`).join('');};
   account.onchange=refreshPlans;refreshPlans();
   if(!d.accounts.length){document.getElementById('subRequest').hidden=true;note(d.message||'برای این حساب امکان مدیریت اشتراک وجود ندارد.',true);}
   document.getElementById('mySubs').innerHTML=d.subscriptions.length?d.subscriptions.map(s=>`<article class="subscription-item"><div class="sub-meta"><h3>${esc(s.plan_name)}</h3><span class="status-pill ${statusClass(s.status)}">${state(s.status)}</span></div><p>سطح دسترسی: <b>${({free:'رایگان',pro:'حرفه‌ای',enterprise:'سازمانی'})[s.tier_code]||'رایگان'}</b></p><p>بازه اعتبار: ${esc(s.start_date)} تا ${esc(s.end_date)}</p><p>مبلغ طرح: ${money(s.price_amount,s.currency)}</p>${['ACTIVE','EXPIRED'].includes(s.status)?`<button class="btn btn-outline btn-sm" data-renew-sub="${s.id}">صدور فاکتور تمدید</button>`:''}</article>`).join(''):'<div class="subscription-empty">برای این حساب هنوز اشتراکی ثبت نشده است.</div>';
   document.getElementById('myInvoices').innerHTML=d.invoices.length?`<div class="tw"><table><thead><tr><th>شماره فاکتور</th><th>طرح</th><th>مبلغ</th><th>سررسید</th><th>وضعیت</th><th>پرداخت</th></tr></thead><tbody>${d.invoices.map(i=>`<tr><td data-label="شماره فاکتور">${esc(i.invoice_number)}</td><td data-label="طرح">${esc(i.plan_name)}</td><td data-label="مبلغ">${money(i.amount,i.currency)}</td><td data-label="سررسید">${esc(i.due_date)}</td><td data-label="وضعیت"><span class="status-pill ${statusClass(i.status)}">${state(i.status)}</span></td><td data-label="پرداخت">${i.status==='UNPAID'&&Number(i.amount)>0?`<button class="btn btn-yellow btn-sm" data-pay-invoice="${i.id}">پرداخت آنلاین</button>`:'—'}</td></tr>`).join('')}</tbody></table></div>`:'<div class="subscription-empty">صورتحسابی برای نمایش وجود ندارد.</div>';
  }catch(e){note(e.message,true);}
 }
 document.getElementById('redeemCodeForm')?.addEventListener('submit',async e=>{e.preventDefault();const field=document.getElementById('subscriptionActivationCode');const code=field.value.trim().toUpperCase();try{const d=await api('/subscriptions/redeem-code',{method:'POST',body:JSON.stringify({code})});note(`اشتراک ${d.plan_name} (${d.tier_code}) با موفقیت فعال شد و تا ${d.end_date} اعتبار دارد.`);field.value='';load();}catch(err){note(err.message,true);}});
 document.getElementById('checkCode')?.addEventListener('click',async()=>{const out=document.getElementById('orderSummary');try{const [account_type,account_id]=document.getElementById('subAccount').value.split('|');const q=await api('/subscriptions/quote',{method:'POST',body:JSON.stringify({account_type,account_id,plan_id:Number(document.getElementById('subPlan').value),code:document.getElementById('discountCode').value})});const n=v=>v.toLocaleString('fa-IR')+(q.currency==='IRT'?' تومان':' ریال');out.textContent=`قیمت: ${n(q.original)} | تخفیف: ${n(q.discount)} | مبلغ نهایی: ${n(q.final)}`;}catch(err){out.textContent=err.message;}});
 document.getElementById('subRequest')?.addEventListener('change',()=>{const out=document.getElementById('orderSummary');if(out)out.textContent='با تغییر حساب یا طرح، کد تخفیف را دوباره بررسی کنید.';});
 document.getElementById('subRequest')?.addEventListener('submit',async e=>{e.preventDefault();try{const [account_type,account_id]=document.getElementById('subAccount').value.split('|');const plan_id=Number(document.getElementById('subPlan').value);if(!plan_id)throw new Error('ابتدا باید طرح فعال توسط مدیر سامانه منتشر شده باشد.');const d=await api('/subscriptions',{method:'POST',body:JSON.stringify({account_type,account_id,plan_id,discount_code:document.getElementById('discountCode')?.value.trim()||null})});note(`درخواست اشتراک و صورتحساب شماره ${d.invoice_id} ثبت شد. وضعیت: ${state(d.status)}. برای تکمیل اشتراک، از دکمه پرداخت آنلاین کنار صورتحساب استفاده کنید.`);load();}catch(err){note(err.message,true);}});
 document.addEventListener('click',async e=>{const b=e.target.closest('[data-renew-sub]');if(!b)return;try{const d=await api(`/subscriptions/${b.dataset.renewSub}/renew`,{method:'POST',body:JSON.stringify({})});note(`صورتحساب تمدید شماره ${d.invoice_id} صادر شد. برای تکمیل اشتراک، از دکمه پرداخت آنلاین کنار صورتحساب استفاده کنید.`);load();}catch(err){note(err.message,true);}});
 document.addEventListener('click',async e=>{const b=e.target.closest('[data-pay-invoice]');if(!b)return;b.disabled=true;try{const d=await api(`/invoices/${b.dataset.payInvoice}/pay`,{method:'POST',body:JSON.stringify({})});if(!d.payment_url)throw new Error('آدرس پرداخت از درگاه دریافت نشد.');window.location.assign(d.payment_url);}catch(err){b.disabled=false;note(err.message,true);}});
 async function showResult(){const q=new URLSearchParams(window.location.search),id=Number(q.get('invoice'));if(!id)return;try{const r=await api(`/invoices/${id}/result`);const paid=r.status==='PAID';const box=document.createElement('section');box.className='pc';
  const line=(t,v)=>{const p=document.createElement('p');p.textContent=`${t}: ${v??'—'}`;box.append(p);};
  const day=v=>v?new Date(v).toLocaleDateString('fa-IR'):null;
  const h=document.createElement('h2');h.textContent=paid?'پرداخت موفق':q.get('payment')==='cancelled'?'پرداخت لغو شد':'پرداخت ناموفق';box.append(h);
  line('شماره صورتحساب',r.invoice_number);line('طرح',r.plan_name);line('مبلغ',Number(r.amount).toLocaleString('fa-IR')+(r.currency==='IRT'?' تومان':' ریال'));
  if(paid){line('کد پیگیری',r.payment_reference);line('تاریخ پرداخت',day(r.paid_at));line('شروع اشتراک',day(r.start_date));line('پایان اشتراک',day(r.end_date));}
  else{line('وضعیت صورتحساب',r.status==='UNPAID'?'پرداخت‌نشده':'غیرقابل پرداخت');if(r.status==='UNPAID'){const b=document.createElement('button');b.className='btn btn-yellow';b.dataset.payInvoice=r.id;b.textContent='تلاش مجدد';box.append(b);}}
  document.querySelector('.content')?.prepend(box);}catch(err){note(err.message,true);}}
 showResult();
 const paymentResult=new URLSearchParams(window.location.search).get('payment');
 if(paymentResult==='success')note('پرداخت با موفقیت تأیید شد و اشتراک فعال گردید.');
 else if(paymentResult==='cancelled')note('پرداخت توسط کاربر لغو شد.',true);
 else if(paymentResult==='failed')note('پرداخت تأیید نشد؛ اشتراک فعال نشده است.',true);
 load();
})();
