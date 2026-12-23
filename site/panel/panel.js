(() => {
  'use strict';
  const TOKEN_KEY = 'sookhtyar_access_token';
  const USER_KEY = 'sookhtyar_user';
  const token = () => sessionStorage.getItem(TOKEN_KEY);
  const $ = (s, root=document) => root.querySelector(s);
  const fa = (n) => Number(n || 0).toLocaleString('fa-IR');
  const esc = (v) => String(v ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const statusText = f => ({PENDING_APPROVAL:'در انتظار تأیید مدیر',PUBLISHED:'منتظر پذیرش تعمیرکار',ASSIGNED:'ارجاع‌شده',IN_PROGRESS:'پذیرش توسط تکنسین',WAITING_CONFIRMATION:'در انتظار تأیید مدیر جایگاه',COMPLETED:'تمام شده',REJECTED:'ردشده',CANCELLED:'لغوشده'}[f.workflow_status] || ({NEW:'در انتظار بررسی',IN_PROGRESS:'در حال تعمیر',COMPLETED:'تکمیل‌شده'}[f.status] || f.status || '—'));
  const priorityClass = p => p === 'فوری' ? 'pill-err' : p === 'متوسط' ? 'pill-warn' : 'pill-ok';
  async function api(path, options={}) {
    const response = await fetch(path, { ...options, headers: { ...(options.headers||{}), ...(token()?{Authorization:`Bearer ${token()}`}:{}) } });
    const data = await response.json().catch(()=>({}));
    if (response.status === 401) { sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(USER_KEY); location.replace('../login.html'); throw new Error('نشست شما پایان یافته است.'); }
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'ارتباط با سرور ناموفق بود.');
    return data;
  }
  function userInfo() {
    let u=null; try { u=JSON.parse(sessionStorage.getItem(USER_KEY)||'null'); } catch {}
    if (u) {
      const name=$('.profile-text h4'); if(name) name.textContent=u.full_name||u.username||'مدیر جایگاه';
      const role=$('.profile-text span'); if(role) role.textContent='مدیر جایگاه';
    }
  }
  function logout() {
    sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(USER_KEY);
    localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(USER_KEY);
    location.replace('/site/index.html');
  }
  window.logoutUser = logout;
  function labelMobileTables(root=document) {
    root.querySelectorAll('table').forEach(table => {
      const headers = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
      table.querySelectorAll('tbody tr').forEach(row => {
        [...row.children].forEach((cell, index) => {
          if (cell.tagName === 'TD' && !cell.hasAttribute('data-label')) {
            cell.setAttribute('data-label', headers[index] || `ستون ${index + 1}`);
          }
        });
      });
    });
  }
  document.addEventListener('DOMContentLoaded', () => {
    userInfo();
    labelMobileTables();
    document.querySelectorAll('[data-logout]').forEach(el=>el.addEventListener('click',e=>{e.preventDefault();logout();}));
    const search=$('.search-box input');
    if(search) search.addEventListener('input',()=>document.querySelectorAll('tbody tr').forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(search.value.trim().toLowerCase())));
    if(location.pathname.endsWith('/dashboard.html')) loadDashboard();
    if(location.pathname.endsWith('/faults.html')){ loadFaults(); const open=new URLSearchParams(location.search).get('id'); if(open) showFaultDetail(open); setInterval(loadFaults,15000); window.addEventListener('pageshow',e=>{if(e.persisted)loadFaults();}); }
    if(location.pathname.endsWith('/stations.html')) loadStationMonitoring();
    const tableObserver = new MutationObserver(() => labelMobileTables());
    document.querySelectorAll('table tbody').forEach(tbody => tableObserver.observe(tbody, {childList:true, subtree:true}));
  });

  async function loadStationMonitoring(){
    const grid=$('.islands-grid');
    const health=$('.system-health-pill');
    if(!grid) return;
    try {
      const payload=await api('/station-monitoring-status');
      const assets=payload.assets||[];
      const healthy=Number(payload.healthy_count||0);
      const faulty=Number(payload.faulty_count||0);
      if(health) health.innerHTML=`<span class="online-dot"></span>${fa(healthy)} تجهیز سالم · ${fa(faulty)} نیازمند پیگیری`;
      grid.innerHTML=assets.map(asset=>{
        const isFaulty=asset.monitoring_status==='FAULTY';
        const pill=isFaulty?'pill-err':'pill-ok';
        const typeLabel=({platform:'سکو',equipment:'تجهیز',part:'قطعه',facility:'امکانات'}[asset.asset_type]||'تجهیز');
        const code=asset.code?` · کد ${esc(asset.code)}`:'';
        const quantity=Number(asset.quantity||1)>1?` · تعداد ${fa(asset.quantity)}`:'';
        return `<div class="island-card ${isFaulty?'faulty':''}">
          <div class="island-head"><span>${esc(asset.name)}</span><span class="status-pill ${pill}">${isFaulty?'هشدار':'فعال'}</span></div>
          <div class="nozzle-row"><span>${typeLabel}${code}${quantity}</span><span class="status-pill ${pill}">${esc(asset.status_label||'سالم')}</span></div>
        </div>`;
      }).join('')||'<div class="empty-state">هنوز تجهیزی برای این جایگاه تعریف نشده است. ابتدا از بخش «امکانات، قطعات و اپراتورها» تجهیزات را ثبت کنید.</div>';
      const search=$('.search-box input');
      if(search){
        search.oninput=()=>grid.querySelectorAll('.island-card').forEach(card=>{card.hidden=!card.textContent.toLowerCase().includes(search.value.trim().toLowerCase());});
      }
    }catch(error){
      console.error('Station monitoring API:',error);
      grid.innerHTML=`<div class="empty-state">دریافت وضعیت تجهیزات از سرور ناموفق بود: ${esc(error.message)}</div>`;
      if(health) health.textContent='خطا در دریافت وضعیت';
    }
  }

  async function loadDashboard(){
    try {
      const [faultPayload,stationPayload,notifPayload]=await Promise.all([api('/faults'),api('/stations'),api('/notifications?limit=8')]);
      const faults=faultPayload.faults||[], stations=stationPayload.stations||[], notifications=notifPayload.notifications||[];
      const active=faults.filter(f=>!['COMPLETED','REJECTED','CANCELLED'].includes(f.workflow_status)&&f.status!=='COMPLETED');
      const urgent=active.filter(f=>f.priority==='فوری').length;
      const inProgress=faults.filter(f=>f.status==='IN_PROGRESS').length;
      const kpis=document.querySelectorAll('.kpi-card');
      if(kpis[0]){$('.kpi-value',kpis[0]).textContent=fa(active.length);$('.kpi-sub',kpis[0]).textContent=`${fa(urgent)} مورد فوری · ${fa(inProgress)} در حال تعمیر`;}
      if(kpis[1]){$('.kpi-value',kpis[1]).textContent=fa(stations.length);$('.kpi-title',kpis[1]).textContent='جایگاه‌های تحت مدیریت';$('.kpi-sub',kpis[1]).textContent='جایگاه‌های متصل به حساب شما';}
      if(kpis[2]){$('.kpi-value',kpis[2]).textContent=fa(notifPayload.unread_count||0);$('.kpi-title',kpis[2]).textContent='اعلان خوانده‌نشده';$('.kpi-sub',kpis[2]).textContent='اعلان‌های مرتبط با جایگاه‌های شما';}
      if(kpis[3]){$('.kpi-value',kpis[3]).textContent=fa(urgent);$('.kpi-title',kpis[3]).textContent='خرابی‌های فوری';$('.kpi-sub',kpis[3]).textContent='نیازمند پیگیری سریع';}
      const badge=$('.station-status-box .online-badge'); if(badge) badge.innerHTML=`<span class="online-dot"></span>${fa(stations.length)} جایگاه متصل`;
      const rows=faults.slice().sort((a,b)=>b.id-a.id).slice(0,6);
      const table=document.querySelector('.dashboard-fault-table tbody, .recent-faults tbody, .fault-table tbody, .dashboard-faults tbody');
      if(table) table.innerHTML=rows.map(f=>`<tr><td><span class="code-badge">#${fa(f.id)}</span></td><td>${esc(f.equipment_type)}</td><td>${esc(f.description)}</td><td>${esc(f.technician_name||'تخصیص نیافته')}</td><td>${esc(statusText(f))}</td><td>${esc(f.created_at ? new Date(f.created_at).toLocaleString('fa-IR') : '—')}</td></tr>`).join('')||'<tr><td colspan="6">درخواستی ثبت نشده است.</td></tr>';
      const islands=$('.islands-grid'); if(islands) islands.innerHTML=stations.map(st=>`<div class="island-card"><div class="island-head"><span>${esc(st.station_name||st.station_id)}</span><span>⛽</span></div><div class="nozzle-row"><span>${esc(st.city_or_district||st.county||'موقعیت ثبت‌نشده')}</span><span class="status-pill pill-ok">متصل</span></div><small>${esc(st.fuel_types||'نوع سوخت ثبت نشده')}</small></div>`).join('')||'<div class="empty-state">جایگاهی به حساب شما متصل نیست.</div>';
      const chart=window.Chart&&document.querySelector('#weeklyChart');
      if(chart){const instance=Chart.getChart(chart);if(instance){const buckets=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()-(6-i));return d.toISOString().slice(0,10)});const counts=buckets.map(day=>faults.filter(f=>String(f.created_at||'').slice(0,10)===day).length);instance.data.labels=buckets.map(x=>new Date(x+'T00:00:00').toLocaleDateString('fa-IR',{weekday:'short'}));if(instance.data.datasets[0])instance.data.datasets[0].data=counts;if(instance.data.datasets[1])instance.data.datasets[1].data=buckets.map(day=>faults.filter(f=>String(f.created_at||'').slice(0,10)===day&&f.status==='COMPLETED').length);instance.update();}}
    } catch(e){console.error('Station dashboard API:',e); const h=$('.page-header');if(h){let m=$('#apiError');if(!m){m=document.createElement('p');m.id='apiError';m.style.color='#b42318';h.appendChild(m)}m.textContent='دریافت بخشی از اطلاعات از سرور ناموفق بود: '+e.message;}}
  }
  async function loadFaults(){
    const table=document.querySelector('table tbody'); if(!table)return;
    try{
      const payload=await api('/faults'); const faults=(payload.faults||[]).slice().sort((a,b)=>b.id-a.id);
      table.innerHTML=faults.map(f=>{
        let actions='—';
        if(f.workflow_status==='PENDING_APPROVAL') actions=`<button class="status-pill pill-ok" data-action="approve" data-id="${f.id}">تأیید و ارجاع</button> <button class="status-pill pill-err" data-action="reject" data-id="${f.id}">رد درخواست</button>`;
        else if(f.workflow_status==='WAITING_CONFIRMATION') actions=`<button class="status-pill pill-ok" data-action="confirm" data-id="${f.id}">تأیید اتمام</button> <button class="status-pill pill-warn" data-action="reopen" data-id="${f.id}">عدم تأیید</button>`;
        else if(f.workflow_status==='PUBLISHED'||f.workflow_status==='ASSIGNED'||f.status==='IN_PROGRESS') actions='در حال پیگیری';
        return `<tr><td><span class="code-badge">#${fa(f.id)}</span></td><td>${esc(f.equipment_type)}</td><td>${esc(f.description)}</td><td><span class="status-pill ${priorityClass(f.priority)}">${esc(f.priority||'عادی')}</span></td><td>${esc(statusText(f))}</td><td><button class="status-pill" data-detail="${f.id}">جزئیات و گزارش</button> ${actions}</td></tr>`;
      }).join('')||'<tr><td colspan="6">درخواستی برای جایگاه‌های شما ثبت نشده است.</td></tr>';
      table.querySelectorAll('[data-action]').forEach(btn=>btn.addEventListener('click',()=>performFaultAction(btn)));
      table.querySelectorAll('[data-detail]').forEach(btn=>btn.addEventListener('click',()=>showFaultDetail(btn.dataset.detail)));
      const q=($('.search-box input')?.value||'').trim().toLowerCase();
      if(q) table.querySelectorAll('tr').forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(q));
    }catch(e){table.innerHTML=`<tr><td colspan="6">${esc(e.message)}</td></tr>`;}
  }
  async function showFaultDetail(id){
    let modal=document.getElementById('faultDetailModal');if(!modal){modal=document.createElement('div');modal.id='faultDetailModal';modal.style.cssText='position:fixed;inset:0;background:#10182899;z-index:9999;display:none;align-items:center;justify-content:center;padding:18px';modal.innerHTML='<section style="background:white;border-radius:16px;max-width:850px;width:100%;max-height:88vh;overflow:auto;padding:22px;direction:rtl"><div style="display:flex;justify-content:space-between;align-items:center"><h2 id="faultDetailTitle">جزئیات خرابی</h2><button id="faultDetailClose" class="status-pill">بستن</button></div><div id="faultDetailBody">در حال دریافت…</div></section>';document.body.appendChild(modal);modal.querySelector('#faultDetailClose').onclick=()=>modal.style.display='none';modal.addEventListener('click',e=>{if(e.target===modal)modal.style.display='none'})}modal.style.display='flex';const body=modal.querySelector('#faultDetailBody');body.textContent='در حال دریافت جزئیات، گزارش تعمیر و تاریخچه…';try{const [fp,hp,ap]=await Promise.all([api('/faults'),api(`/faults/${id}/history`),api(`/faults/${id}/actions`)]);const f=(fp.faults||[]).find(x=>Number(x.id)===Number(id));if(!f)throw Error('خرابی در دسترس نیست');modal.querySelector('#faultDetailTitle').textContent=`جزئیات مأموریت #${fa(id)}`;const actions=ap||[],timeline=hp.timeline||[];const decide=f.workflow_status==='WAITING_CONFIRMATION'?`<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:18px"><button class="status-pill pill-ok" data-action="confirm" data-id="${f.id}">تأیید نهایی تعمیر</button><button class="status-pill pill-warn" data-action="reopen" data-id="${f.id}">عدم تأیید</button></div>`:'';body.innerHTML=`<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:14px 0"><div><b>تجهیز</b><p>${esc(f.equipment_type)}</p></div><div><b>وضعیت</b><p>${esc(statusText(f))}</p></div><div><b>تعمیرکار</b><p>${esc(f.technician_name||'تخصیص نیافته')}</p></div><div><b>اولویت</b><p>${esc(f.priority||'عادی')}</p></div><div><b>زمان ثبت</b><p>${esc(f.created_at||'—')}</p></div></div><h3>شرح خرابی</h3><p>${esc(f.description)}</p><h3>گزارش اقدامات تعمیرکار</h3>${actions.length?actions.map(a=>`<article style="padding:12px;border:1px solid #eaecf0;border-radius:10px;margin:8px 0"><b>${esc(a.technician_name||'تعمیرکار')}</b><p>${esc(a.action_description)}</p><small>${esc(a.notes||'بدون توضیح')} · ${esc(a.performed_at||'')}</small></article>`).join(''):'<p>هنوز گزارشی از تعمیر ثبت نشده است.</p>'}<h3>تاریخچه عملیات</h3>${timeline.length?timeline.map(x=>`<div style="padding:9px;border-bottom:1px solid #eaecf0"><b>${esc(x.title||x.event)}</b><p>${esc(x.details||'')}</p><small>${esc(x.actor_name||'')} · ${esc(x.created_at||'')}</small></div>`).join(''):'<p>تاریخچه‌ای ثبت نشده است.</p>'}${decide}`;body.querySelectorAll('[data-action]').forEach(b=>b.addEventListener('click',()=>performFaultAction(b)));}catch(e){body.textContent='خطا در دریافت جزئیات: '+e.message}}
  window.showFaultDetail = showFaultDetail;
  async function performFaultAction(btn){
    const id=btn.dataset.id, action=btn.dataset.action;
    let path=`/faults/${id}/approve`, body={};
    if(action==='reject'){path=`/faults/${id}/reject`;body={reason:prompt('دلیل رد درخواست را وارد کنید:')||'درخواست توسط مدیر جایگاه رد شد.'};}
    if(action==='confirm')path=`/faults/${id}/confirm-completion`;
    if(action==='reopen'){path=`/faults/${id}/reject-completion`;body={reason:prompt('دلیل عدم تأیید اتمام را وارد کنید:')||'نیاز به ادامه تعمیر دارد.'};}
    if((action==='reject'||action==='reopen')&&!body.reason)return;
    btn.disabled=true;
    try{await api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const modal=document.getElementById('faultDetailModal');if(modal)modal.style.display='none';if(location.pathname.endsWith('/faults.html'))await loadFaults();}
    catch(e){alert(e.message);btn.disabled=false;}
  }
})();

// داده‌های زنده صفحه‌های تکنسین‌ها، تاریخچه و شمارنده خرابی
(() => {
  const page = location.pathname.split('/').pop();
  if (!['calendar.html', 'maint-history.html', 'faults.html'].includes(page)) return;
  const body = document.querySelector('main tbody');
  const pill = document.querySelector('.system-health-pill');
  const fa = n => n.toLocaleString('fa-IR');
  const esc = v => String(v || '—').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const api = async path => {
    const r = await fetch(path, {headers: {Authorization: 'Bearer ' + sessionStorage.getItem('sookhtyar_access_token')}});
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    return r.json();
  };
  const active = f => !['COMPLETED', 'REJECTED', 'CANCELLED'].includes(f.workflow_status) && f.status !== 'COMPLETED';
  const rows = (list, cols, empty) => list.length ? list.join('') : `<tr><td colspan="${cols}">${empty}</td></tr>`;
  if (page !== 'faults.html' && body) body.innerHTML = '';
  if (pill) pill.textContent = 'در حال دریافت…';

  async function load() {
    try {
      const faults = (await api('/faults')).faults || [];
      if (page === 'faults.html') {
        if (pill) pill.textContent = `${fa(faults.filter(active).length)} خرابی فعال`;
      } else if (page === 'calendar.html') {
        const all = (await api('/station-technicians')).technicians || [];
        const techs = [...new Map(all.map(t => [t.id, t])).values()];
        let busy = 0, free = 0;
        const list = techs.map(t => {
          const jobs = faults.filter(f => active(f) && f.assigned_technician_id === t.id);
          const state = !t.is_active || !t.has_active_account ? 'غیرفعال' : jobs.length ? `در حال انجام ${fa(jobs.length)} مأموریت` : 'آزاد';
          if (state === 'آزاد') free++; else if (state !== 'غیرفعال') busy++;
          return `<tr><td>${esc(t.full_name)}</td><td>${esc(t.specialty)}</td><td>${jobs.map(f => `${esc(f.description)} (#${f.id})`).join('<br>') || '—'}</td><td>${jobs.map(f => esc(f.technician_assigned_at)).join('<br>') || '—'}</td><td><span class="${jobs.length ? 'badge-repair' : 'badge-done'}">${state}</span></td></tr>`;
        });
        body.innerHTML = rows(list, 5, 'تکنسینی برای این جایگاه ثبت نشده است.');
        if (pill) pill.textContent = `${fa(busy)} تکنسین فعال، ${fa(free)} تکنسین آزاد`;
      } else {
        const done = faults.filter(f => f.workflow_status === 'COMPLETED' || f.status === 'COMPLETED');
        body.innerHTML = rows(done.map(f => `<tr><td><span class="code-badge">#${f.id}</span></td><td>${esc(f.equipment_type)}</td><td>تعمیر: ${esc(f.description)}</td><td>${esc(f.last_technician_name)}</td><td>ثبت: ${esc(f.created_at)}</td><td><span class="badge-done">تمام شده</span> <button class="status-pill" data-detail="${f.id}">جزئیات و گزارش</button></td></tr>`), 6, 'هنوز تعمیر تکمیل‌شده‌ای ثبت نشده است.');
        body.querySelectorAll('[data-detail]').forEach(b => b.addEventListener('click', () => window.showFaultDetail(b.dataset.detail)));
        const head = document.querySelectorAll('main thead th')[4];
        if (head) head.textContent = 'تاریخ ثبت خرابی';
        if (pill) pill.textContent = `${fa(done.length)} تعمیر تکمیل‌شده`;
      }
    } catch (e) {
      if (pill) pill.textContent = 'خطا در دریافت: ' + e.message;
    }
  }
  load();
  setInterval(load, 30000);
})();
