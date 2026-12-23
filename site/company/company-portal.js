(() => {
  'use strict';
  const TOKEN='sookhtyar_access_token';
  const token=()=>sessionStorage.getItem(TOKEN);
  const $=(s,r=document)=>r.querySelector(s);
  const $$=(s,r=document)=>[...r.querySelectorAll(s)];
  const fa=v=>String(v??0).replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
  const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const date=v=>v?new Date(String(v).slice(0,10)+'T00:00:00').toLocaleDateString('fa-IR'):'—';
  const status=f=>({PENDING_APPROVAL:'در انتظار تأیید جایگاه',PUBLISHED:'منتظر پذیرش تعمیرکار',ASSIGNED:'ارجاع‌شده',IN_PROGRESS:'در حال تعمیر',WAITING_CONFIRMATION:'در انتظار تأیید نهایی',COMPLETED:'تکمیل‌شده',REJECTED:'ردشده',CANCELLED:'لغوشده'}[f.workflow_status]||f.status||'—');
  async function api(path,opts={}){
    const r=await fetch(path,{...opts,headers:{...(opts.headers||{}),...(token()?{Authorization:`Bearer ${token()}`}:{})}});
    const d=await r.json().catch(()=>({}));
    if(r.status===401){sessionStorage.removeItem(TOKEN);sessionStorage.removeItem('sookhtyar_user');location.replace('../login.html');throw Error('نشست شما پایان یافته است.');}
    if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'ارتباط با سرور ناموفق بود.');return d;
  }
  function showError(err){let el=$('#companyApiError');if(!el){el=document.createElement('p');el.id='companyApiError';el.style.cssText='color:#b42318;padding:10px 14px';const host=$('.content')||document.body;host.prepend(el);}el.textContent=err.message||'خطا در دریافت اطلاعات.';}
  const when=v=>v?new Date(v.includes('T')?v:v.replace(' ','T')).toLocaleString('fa-IR',{dateStyle:'short',timeStyle:'short'}):'—';
  if(/\/(technicians|missions|reports)\.html/.test(location.pathname)){document.querySelectorAll('tbody').forEach(x=>x.innerHTML='');document.querySelectorAll('.stats .stat b').forEach(x=>x.textContent='—');}
  const demo=document.getElementById('assignTechnician');if(demo)demo.innerHTML='<option value="">در حال دریافت تکنسین‌ها…</option>';
  async function missions(){
    const p=await api('/faults'),rows=$('tbody');if(!rows)return;
    rows.innerHTML=(p.faults||[]).slice().sort((a,b)=>b.id-a.id).map(f=>`<tr><td><a href="mission-detail.html?id=${f.id}">#${fa(f.id)}</a> · ${esc(f.equipment_type)}<br><small>${when(f.created_at||f.reported_at)}</small></td><td>${esc(f.station_name||f.station_id)}</td><td>${esc(f.priority||'عادی')}</td><td>${esc(status(f))}</td><td>${esc(f.technician_name||'تخصیص نیافته')}</td><td><a href="mission-detail.html?id=${f.id}">جزئیات</a>${['PUBLISHED','IN_PROGRESS','REASSIGNMENT_REQUESTED'].includes(f.workflow_status)?` · <a href="assign.html?id=${f.id}">${f.workflow_status==='PUBLISHED'?'تخصیص':'تخصیص مجدد'}</a>`:''}</td></tr>`).join('')||'<tr><td colspan="6">ماموریتی برای شرکت شما ثبت نشده است.</td></tr>';
  }
  async function technicians(){
    if(!document.getElementById('techCss')){const s=document.createElement('style');s.id='techCss';s.textContent=`
      table.tc,table.tc tbody{display:block;border:0;width:100%}table.tc thead{display:none}
      table.tc tbody{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(260px,100%),1fr));gap:14px}
      table.tc tr{display:flex;flex-direction:column;gap:6px;padding:18px;border:1px solid #8885;border-top:4px solid #f5b301;border-radius:14px}
      table.tc td{display:flex;justify-content:space-between;gap:12px;border:0;padding:4px 0}table.tc td::before{content:attr(data-h);opacity:.65}`;document.head.append(s);}
    const [ts,fp]=await Promise.all([api('/technicians'),api('/faults')]),rows=$('tbody');if(!rows)return;
    rows.innerHTML=ts.map(t=>{const active=(fp.faults||[]).filter(f=>f.assigned_technician_id===t.id&&!['COMPLETED','CANCELLED','REJECTED'].includes(f.workflow_status||f.status)).length;return `<tr><td><a href="technician-profile.html?id=${t.id}">${esc(t.full_name)}</a><small>${esc(t.specialty||'بدون تخصص ثبت‌شده')}</small></td><td><span class="bdg ${t.is_active?(t.has_active_account?'g':'o'):'n'}">${t.is_active?(t.has_active_account?'فعال':'بدون حساب ورود'):'غیرفعال'}</span></td><td>${fa(active)} مأموریت فعال</td><td>—</td><td><a href="technician-edit.html?id=${t.id}">ویرایش</a> · <button type="button" data-toggle-tech="${t.id}" data-active="${t.is_active?1:0}">${t.is_active?'غیرفعال‌سازی':'فعال‌سازی'}</button></td></tr>`}).join('')||'<tr><td colspan="5">تعمیرکاری ثبت نشده است.</td></tr>';{const tb=rows.closest('table');tb.classList.add('tc');const hs=[...tb.querySelectorAll('thead th')].map(x=>x.textContent);rows.querySelectorAll('tr').forEach(r=>[...r.children].forEach((d,n)=>d.dataset.h=hs[n]||''));}
    rows.querySelectorAll('[data-toggle-tech]').forEach(b=>b.addEventListener('click',async()=>{b.disabled=true;const id=b.dataset.toggleTech,action=b.dataset.active==='1'?'deactivate':'activate';try{await api(`/technicians/${id}/${action}`,{method:'PATCH'});await technicians()}catch(e){showError(e);b.disabled=false}}));
  }
  async function maintenance(){
    const [p,st]=await Promise.all([api('/maintenance/plans'),api('/maintenance/statistics')]),rows=$('tbody');
    const stats=$$('.stats .stat');const vals=[st.total_plans??p.total,st.overdue_services??0,st.total_records??0];stats.forEach((x,i)=>{const b=$('b',x);if(b&&vals[i]!==undefined)b.textContent=fa(vals[i]);});
    if(rows)rows.innerHTML=(p.plans||[]).map(x=>`<tr><td>${esc(x.equipment_type)}</td><td>${esc(x.station_name||x.station_id)}</td><td>${date(x.next_service_date)}</td><td><span class="bdg ${x.service_status==='عقب‌افتاده'?'r':x.service_status==='سررسید امروز'?'o':'g'}">${esc(x.service_status)}</span></td><td><a href="maintenance-run.html?id=${x.id}">ثبت اجرا</a> · <a href="maintenance-edit.html?id=${x.id}">ویرایش</a></td></tr>`).join('')||'<tr><td colspan="5">برنامه سرویسی ثبت نشده است.</td></tr>';
  }
  async function technicianCreateForm(){
    const form=$('#technicianCreateForm');if(!form)return;
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{const data={full_name:$('#techFullName').value.trim(),phone:$('#techPhone').value.trim()||null,specialty:[...$$('input[name=techSpecialties]:checked')].map(x=>x.value).join(', '),specialties:[...$$('input[name=techSpecialties]:checked')].map(x=>x.value),username:$('#techUsername').value.trim(),password:$('#techPassword').value};const result=await api('/technicians',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});alert(`تعمیرکار با شناسه ${fa(result.technician_id)} ثبت شد و حساب ورود او نیز ساخته شد.`);location.href='technicians.html';}catch(err){showError(err);b.disabled=false;}});
  }
  async function technicianEditForm(){
    const form=$('#technicianEditForm');if(!form)return;const id=Number(new URLSearchParams(location.search).get('id'));if(!id){showError(new Error('شناسه تعمیرکار در نشانی صفحه مشخص نیست.'));return;}
    const tech=await api(`/technicians/${id}`);$('#techFullName').value=tech.full_name||'';$('#techPhone').value=tech.phone||'';$$('input[name=techSpecialties]').forEach(x=>{x.checked=(tech.specialties_json?JSON.parse(tech.specialties_json):String(tech.specialty||'').split(',').map(v=>v.trim())).includes(x.value)});
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{await api(`/technicians/${id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({full_name:$('#techFullName').value.trim(),phone:$('#techPhone').value.trim()||null,specialty:[...$$('input[name=techSpecialties]:checked')].map(x=>x.value).join(', ')||null,specialties:[...$$('input[name=techSpecialties]:checked')].map(x=>x.value)})});location.href='technicians.html';}catch(err){showError(err);b.disabled=false;}});
    $('#resetTechPassword')?.addEventListener('click',async()=>{const pw=prompt('رمز جدید تکنسین را وارد کنید (حداقل ۸ نویسه):');if(!pw)return;if(pw.length<8){alert('رمز باید حداقل ۸ نویسه باشد.');return;}try{await api(`/technicians/${id}/reset-password`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({new_password:pw})});alert('رمز بازنشانی شد؛ نشست‌های قبلی باطل شدند.');}catch(e){showError(e);}});
  }
  async function missionDetail(){
    const id=Number(new URLSearchParams(location.search).get('id'));if(!id)return;const [fp,hp]=await Promise.all([api('/faults'),api(`/faults/${id}/history`)]);const f=(fp.faults||[]).find(x=>x.id===id);if(!f){showError(new Error('مأموریت در محدوده شرکت شما پیدا نشد.'));return;}
    const h=$('.ph h1'),sub=$('.ph p');if(h)h.textContent=`مأموریت #${fa(id)} · ${f.equipment_type}`;if(sub)sub.textContent=`${f.station_name||f.station_id} · ${status(f)}`;
    const kv=$('.kv');if(kv)kv.innerHTML=`<div><span>جایگاه</span>${esc(f.station_name||f.station_id)}</div><div><span>اولویت</span>${esc(f.priority||'عادی')}</div><div><span>شرح خرابی</span>${esc(f.description)}</div><div><span>تعمیرکار</span>${esc(f.technician_name||'تخصیص نیافته')}</div><div><span>ریسک ایمنی</span>${f.is_safety_risk?'دارد':'گزارش نشده'}</div><div><span>وضعیت</span>${esc(status(f))}</div>`;
    const timeline=$('.tl');if(timeline){const names={SUBMITTED_BY_OPERATOR:'ثبت درخواست',APPROVED:'تأیید مدیر جایگاه',REJECTED:'رد درخواست',ACCEPTED:'پذیرش مأموریت',MANAGER_REASSIGNED:'تخصیص یا تغییر تعمیرکار',TECHNICIAN_UNABLE:'عدم امکان انجام',TECHNICIAN_DECLINED:'رد مأموریت توسط تعمیرکار',AWAITING_CONFIRMATION:'ارسال برای تأیید نهایی',COMPLETED:'تأیید نهایی تعمیر'};timeline.innerHTML=(hp.workflow_history||[]).map(x=>`<li><div>${esc(names[x.event_type]||x.event_type)}<small>${date(x.created_at)}${x.reason?' · '+esc(x.reason):''}</small></div></li>`).join('')||'<li><div>تاریخچه‌ای ثبت نشده است.</div></li>';}
    const action=$$('.row a').find(a=>/تخصیص مجدد/.test(a.textContent));if(action)action.href=`assign.html?id=${id}`;
  }
  async function technicianProfile(){
    const id=Number(new URLSearchParams(location.search).get('id'));if(!id)return;const [t,fp]=await Promise.all([api(`/technicians/${id}`),api('/faults')]);const mine=(fp.faults||[]).filter(f=>f.assigned_technician_id===id).sort((a,b)=>b.id-a.id);const h=$('.ph h1'),sub=$('.ph p');if(h)h.textContent=`پروفایل ${t.full_name}`;if(sub)sub.textContent=`${t.specialty||'بدون تخصص'} · ${t.phone||'شماره تماس ثبت نشده'}`;
    const stats=$$('.stats .stat'),active=mine.filter(f=>f.status==='IN_PROGRESS').length,done=mine.filter(f=>f.status==='COMPLETED').length;[active,done,mine.length].forEach((v,i)=>{const b=$('b',stats[i]);if(b)b.textContent=fa(v)});
    const rows=$('tbody');if(rows)rows.innerHTML=mine.map(f=>`<tr><td><a href="mission-detail.html?id=${f.id}">#${fa(f.id)} · ${esc(f.equipment_type)}</a></td><td>${date(f.created_at)}</td><td>${esc(status(f))}</td></tr>`).join('')||'<tr><td colspan="3">ماموریتی برای این تعمیرکار ثبت نشده است.</td></tr>';
    const edit=$$('.ph a').find(a=>/ویرایش/.test(a.textContent));if(edit)edit.href=`technician-edit.html?id=${id}`;
  }
  async function assignMissionForm(){
    const form=$('#assignMissionForm');if(!form)return;const id=Number(new URLSearchParams(location.search).get('id'));if(!id){showError(new Error('شناسه مأموریت در نشانی صفحه مشخص نیست.'));return;}
    const [fp,techs]=await Promise.all([api('/faults'),api('/technicians')]);const fault=(fp.faults||[]).find(x=>x.id===id);if(!fault){showError(new Error('مأموریت در محدوده شرکت شما پیدا نشد.'));return;}
    $('#assignFaultId').value=id;const h=$('.ph p');if(h)h.textContent=`${fault.station_name||fault.station_id} · ${fault.equipment_type} · اولویت ${fault.priority}`;const alertBox=$('.al');if(alertBox)alertBox.innerHTML=`<b>${fault.is_safety_risk?'هشدار ایمنی':'وضعیت مأموریت'}</b>${esc(fault.priority)} · ${esc(status(fault))}`;
    const select=$('#assignTechnician');const busy=new Set((fp.faults||[]).filter(x=>x.id!==id&&x.status==='IN_PROGRESS').map(x=>x.assigned_technician_id).filter(Boolean));const eligible=techs.filter(t=>t.is_active&&t.has_active_account&&t.id!==fault.assigned_technician_id&&!busy.has(t.id));select.innerHTML='<option value="">انتخاب تعمیرکار…</option>'+eligible.map(t=>`<option value="${t.id}">${esc(t.full_name)} · ${esc(t.specialty||'بدون تخصص')}</option>`).join('');
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{await api(`/faults/${id}/assign`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({technician_id:Number(select.value),notes:$('#assignNotes').value.trim()||null})});alert('مأموریت با موفقیت به تعمیرکار تخصیص داده شد.');location.href='missions.html';}catch(err){showError(err);b.disabled=false;}});
  }
  async function maintenanceCreateForm(){
    const form=$('#maintenanceCreateForm');if(!form)return;const sp=await api('/stations');const select=$('#planStation');select.innerHTML='<option value="">انتخاب جایگاه…</option>'+(sp.stations||[]).map(x=>`<option value="${esc(x.station_id)}">${esc(x.station_name)}</option>`).join('');
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{await api('/maintenance/plans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({station_id:select.value,equipment_type:$('#planEquipment').value.trim(),interval_days:Number($('#planInterval').value),last_service_date:$('#planLastDate').value||null,next_service_date:$('#planNextDate').value,description:$('#planDescription').value.trim()||null})});location.href='maintenance.html';}catch(err){showError(err);b.disabled=false;}});
  }
  async function maintenanceEditForm(){
    const form=$('#maintenanceEditForm');if(!form)return;const id=Number(new URLSearchParams(location.search).get('id'));if(!id){showError(new Error('شناسه برنامه سرویس در نشانی صفحه مشخص نیست.'));return;}const plan=await api(`/maintenance/plans/${id}`);$('#planEquipment').value=plan.equipment_type||'';$('#planStationName').value=plan.station_name||plan.station_id;$('#planInterval').value=plan.interval_days;$('#planLastDate').value=plan.last_service_date||'';$('#planNextDate').value=plan.next_service_date||'';$('#planDescription').value=plan.description||'';
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{await api(`/maintenance/plans/${id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({equipment_type:$('#planEquipment').value.trim(),interval_days:Number($('#planInterval').value),last_service_date:$('#planLastDate').value||null,next_service_date:$('#planNextDate').value,description:$('#planDescription').value.trim()||null})});location.href='maintenance.html';}catch(err){showError(err);b.disabled=false;}});
  }
  async function maintenanceRunForm(){
    const form=$('#maintenanceRunForm');if(!form)return;const id=Number(new URLSearchParams(location.search).get('id'));if(!id){showError(new Error('شناسه برنامه سرویس در نشانی صفحه مشخص نیست.'));return;}const [plan,techs]=await Promise.all([api(`/maintenance/plans/${id}`),api('/technicians')]);const h=$('.ph p');if(h)h.textContent=`${plan.equipment_type} · ${plan.station_name||plan.station_id}`;const sel=$('#serviceTechnician');sel.innerHTML='<option value="">بدون انتخاب</option>'+techs.filter(t=>t.is_active&&t.has_active_account).map(t=>`<option value="${t.id}">${esc(t.full_name)}</option>`).join('');const today=new Date();$('#serviceDate').value=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-');
    form.addEventListener('submit',async e=>{e.preventDefault();const b=form.querySelector('[type=submit]');b.disabled=true;try{await api(`/maintenance/plans/${id}/records`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({service_date:$('#serviceDate').value,technician_id:sel.value?Number(sel.value):null,result:$('#serviceResult').value.trim()})});location.href='maint-history.html';}catch(err){showError(err);b.disabled=false;}});
  }
  async function notifications(){
    const p=await api('/notifications?limit=100'),box=$('.pc .nrow')?.parentElement||$('.pc');if(!box)return;
    box.innerHTML=(p.notifications||[]).map(n=>`<div class="nrow ${n.is_read?'':'un'}"><div><b>${esc(n.title)}</b><small>${esc(n.message)} · ${date(n.created_at)}</small></div><span>${n.is_read?'<span class="bdg n">خوانده‌شده</span>':`<button type="button" data-read="${n.id}">خواندم</button>`}</span></div>`).join('')||'<div class="empty">اعلانی برای نمایش وجود ندارد.</div>';
    box.querySelectorAll('[data-read]').forEach(b=>b.addEventListener('click',async()=>{b.disabled=true;try{await api(`/notifications/${b.dataset.read}/read`,{method:'PATCH'});await notifications()}catch(e){showError(e)}}));
  }
  async function reports(){
    const [s,t,tr]=await Promise.all([api('/reports/summary'),api('/reports/technicians'),api('/reports/fault-trend?period=weekly')]);
    const stats=$$('.stats .stat'),f=s.faults||{},tech=s.technicians||{};const values=[f.completed_faults||0,f.total_faults?Math.round((f.completed_faults/f.total_faults)*100)+'٪':'—',tech.active_technicians||0,f.urgent_faults||0];
    stats.forEach((x,i)=>{const b=$('b',x);if(b&&values[i]!==undefined)b.textContent=fa(values[i]);});
    const table=$('tbody');if(table)table.innerHTML=(t.technicians||[]).map(x=>`<tr><td>${esc(x.full_name)}</td><td>${fa(x.completed_faults||0)}</td><td>${fa(x.total_repair_actions||0)} اقدام</td><td>—</td></tr>`).join('')||'<tr><td colspan="4">داده‌ای برای گزارش وجود ندارد.</td></tr>';
    const bars=$('.bars');if(bars){const data=tr.data||[],max=Math.max(1,...data.map(x=>x.count));bars.innerHTML=data.map(x=>`<div style="height:${Math.max(5,x.count/max*100)}%" data-l="${esc(x.label)}" title="${fa(x.count)}"></div>`).join('')||'<p>داده‌ای برای نمودار وجود ندارد.</p>';}
  }
  async function calendar(){
    const p=await api('/maintenance/plans'),cal=$('.cal');if(!cal)return;
    const plans=p.plans||[];cal.style.gridTemplateColumns='repeat(2,minmax(0,1fr))';cal.innerHTML=plans.map(x=>`<div class="ev" style="padding:14px;min-height:74px"><b>${date(x.next_service_date)}</b><i>${esc(x.station_name||x.station_id)} · ${esc(x.equipment_type)}</i><small>${esc(x.service_status)}</small></div>`).join('')||'<div class="empty">برنامه‌ای برای نمایش وجود ندارد.</div>';
  }
  async function history(){
    const p=await api('/maintenance/plans'),plans=p.plans||[];const all=await Promise.all(plans.map(x=>api(`/maintenance/plans/${x.id}/records`)));const records=all.flatMap(x=>x.records||[]).sort((a,b)=>String(b.service_date).localeCompare(String(a.service_date)));const rows=$('tbody');if(rows)rows.innerHTML=records.map(r=>{const plan=plans.find(x=>x.id===r.plan_id)||{};return `<tr><td>${esc(plan.equipment_type)} · ${esc(plan.station_name||plan.station_id)}</td><td>${esc(r.technician_name||'ثبت نشده')}</td><td>${date(r.service_date)}</td><td><span class="bdg g">ثبت‌شده</span></td></tr>`}).join('')||'<tr><td colspan="4">سابقه سرویسی ثبت نشده است.</td></tr>';
  }
  const path=location.pathname;
  const $all=s=>[...document.querySelectorAll(s)];
  const run=path.endsWith('/missions.html')?missions:path.endsWith('/technicians.html')?technicians:path.endsWith('/maintenance.html')?maintenance:(path.endsWith('/notifications.html')||path.endsWith('/notif-history.html'))?notifications:path.endsWith('/reports.html')?reports:path.endsWith('/calendar.html')?calendar:path.endsWith('/maint-history.html')?history:path.endsWith('/technician-add.html')?technicianCreateForm:path.endsWith('/technician-edit.html')?technicianEditForm:path.endsWith('/technician-profile.html')?technicianProfile:path.endsWith('/mission-detail.html')?missionDetail:path.endsWith('/assign.html')?assignMissionForm:path.endsWith('/maintenance-add.html')?maintenanceCreateForm:path.endsWith('/maintenance-edit.html')?maintenanceEditForm:path.endsWith('/maintenance-run.html')?maintenanceRunForm:null;
  if(run)run().catch(showError);
})();
