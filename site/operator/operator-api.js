(() => {
  'use strict';
  const TOKEN='sookhtyar_access_token';
  const token=()=>sessionStorage.getItem(TOKEN);
  const $=(s,r=document)=>r.querySelector(s);
  const fa=v=>String(v??'').replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
  const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const label=f=>({PENDING_APPROVAL:'در انتظار تأیید مدیر جایگاه',PUBLISHED:'منتظر پذیرش تعمیرکار',ASSIGNED:'ارجاع‌شده',IN_PROGRESS:'در حال تعمیر',WAITING_CONFIRMATION:'در انتظار تأیید اتمام',COMPLETED:'تکمیل‌شده',REJECTED:'ردشده',CANCELLED:'لغوشده'}[f.workflow_status]||({NEW:'در انتظار بررسی',IN_PROGRESS:'در حال تعمیر',COMPLETED:'تکمیل‌شده'}[f.status]||'—'));
  async function api(path,options={}){
    const r=await fetch(path,{...options,headers:{...(options.headers||{}),...(token()?{Authorization:`Bearer ${token()}`}:{})}});
    const d=await r.json().catch(()=>({}));
    if(r.status===401){sessionStorage.removeItem(TOKEN);sessionStorage.removeItem('sookhtyar_user');location.replace('../login.html');throw Error('نشست شما پایان یافته است.');}
    if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'ارتباط با سرور ناموفق بود.');
    return d;
  }
  const priorityPill=p=>`<span class="bdg ${p==='فوری'?'r':p==='متوسط'?'o':'n'}">${esc(p||'عادی')}</span>`;
  const date=s=>s?new Date(s).toLocaleString('fa-IR'):'—';
  async function loadDashboard(){
    const [me,fp,sp,np]=await Promise.all([api('/auth/me'),api('/faults'),api('/stations'),api('/notifications?limit=10')]);
    const user=me.user||me, faults=fp.faults||[], stations=sp.stations||[];
    if($('#userName'))$('#userName').textContent=user.full_name||user.username;
    if($('#welcomeName'))$('#welcomeName').textContent=user.full_name||user.username;
    if($('#unreadCount'))$('#unreadCount').textContent=fa(np.unread_count||0);
    const stats=[
      {value:stations.length,label:'جایگاه‌های متصل',icon:'store',tone:'y',dot:'#ffc21a',link:'جایگاه‌ها'},
      {value:faults.filter(f=>['PENDING_APPROVAL','PUBLISHED','ASSIGNED'].includes(f.workflow_status)).length,label:'در انتظار رسیدگی',icon:'alert',tone:'r',dot:'#e5484d',link:'درخواست‌ها'},
      {value:faults.filter(f=>f.status==='COMPLETED').length,label:'تعمیرات تکمیل‌شده',icon:'check',tone:'g',dot:'#3dba7d',link:'سوابق'},
      {value:faults.filter(f=>f.status==='IN_PROGRESS').length,label:'در حال تعمیر',icon:'cal',tone:'b',dot:'#3b82f6',link:'جزئیات'}
    ];
    const icons={store:'⛽',alert:'⚠',check:'✓',cal:'◷'};
    if($('#stats'))$('#stats').innerHTML=stats.map(x=>`<article class="stat"><div class="stat-main"><div class="stat-text"><strong>${fa(x.value)}</strong><span><i class="dot" style="background:${x.dot}"></i>${x.label}</span></div><div class="stat-ico ${x.tone}">${icons[x.icon]}</div></div><a class="stat-foot" href="faults.html">مشاهده ${x.link} ←</a></article>`).join('');
    const counts=['فوری','متوسط','عادی'].map(p=>({label:p,value:faults.filter(f=>f.priority===p).length,color:p==='فوری'?'#e5484d':p==='متوسط'?'#ffc21a':'#3dba7d'}));
    const total=faults.length;let offset=0;const R=85,C=2*Math.PI*R,svg=$('#donutSvg');
    if(svg){svg.innerHTML='';counts.forEach(x=>{const el=document.createElementNS('http://www.w3.org/2000/svg','circle');const len=total?x.value/total*C:0;el.setAttribute('cx','110');el.setAttribute('cy','110');el.setAttribute('r',R);el.setAttribute('fill','none');el.setAttribute('stroke',x.color);el.setAttribute('stroke-width','36');el.setAttribute('stroke-dasharray',`${len} ${C-len}`);el.setAttribute('stroke-dashoffset',-offset);svg.appendChild(el);offset+=len;});}
    if($('#donutTotal'))$('#donutTotal').textContent=fa(total);
    if($('#legend'))$('#legend').innerHTML=counts.map(x=>`<div class="legend-row"><span class="lbl"><i class="dot" style="background:${x.color}"></i>${x.label}</span><span class="cnt">${fa(x.value)}</span></div>`).join('');
    const tbody=$('#faultRows');if(tbody)tbody.innerHTML=faults.slice().sort((a,b)=>b.id-a.id).slice(0,6).map(f=>`<tr><td>#${fa(f.id)}</td><td>${esc(f.station_name||f.station_id)}</td><td>${esc(f.equipment_type)}</td><td>${priorityPill(f.priority)}</td><td>${esc(label(f))}</td><td>${date(f.created_at)}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">خرابی ثبت‌شده‌ای وجود ندارد.</td></tr>';
    const station=stations[0];if($('#maintTitle'))$('#maintTitle').textContent=station?.station_name||'جایگاه متصل';if($('#maintSub'))$('#maintSub').textContent=station?[station.city_or_district,station.county].filter(Boolean).join(' · '):'هنوز جایگاهی به حساب شما متصل نشده است';if($('#maintDate'))$('#maintDate').textContent='اطلاعات از پایگاه داده';
    const trend=$('#trendSvg');if(trend){const days=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()-6+i);return d.toISOString().slice(0,10)});const vals=days.map(day=>faults.filter(f=>String(f.created_at||'').slice(0,10)===day).length);const max=Math.max(1,...vals),L=62,R=780,T=18,B=238,X=i=>L+i*(R-L)/6,Y=v=>B-v/max*(B-T);let html='';for(let v=0;v<=max;v+=Math.max(1,Math.ceil(max/4)))html+=`<line x1="${L}" x2="${R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e8ebf0"/><text x="${L-22}" y="${Y(v)+5}" font-size="15" fill="#3a4352" text-anchor="middle">${fa(v)}</text>`;days.forEach((d,i)=>{html+=`<line x1="${X(i)}" x2="${X(i)}" y1="${T}" y2="${B}" stroke="#e8ebf0"/><text x="${X(i)}" y="${B+30}" font-size="14" fill="#3a4352" text-anchor="middle">${new Date(d+'T00:00:00').toLocaleDateString('fa-IR',{weekday:'short'})}</text>`});const pts=vals.map((v,i)=>`${X(i)},${Y(v)}`);html+=`<polyline points="${pts.join(' ')}" fill="none" stroke="#ffc21a" stroke-width="3"/>`;vals.forEach((v,i)=>html+=`<circle cx="${X(i)}" cy="${Y(v)}" r="5" fill="#ffc21a"><title>${fa(v)}</title></circle>`);trend.innerHTML=html;}
  }
  async function loadFaults(){const p=await api('/faults'),rows=$('tbody');if(!rows)return;rows.innerHTML=(p.faults||[]).slice().sort((a,b)=>b.id-a.id).map(f=>`<tr><td><b>${fa(f.id)}</b></td><td>${esc(f.station_name||f.station_id)} · ${esc(f.equipment_type)}</td><td>${priorityPill(f.priority)}</td><td>${esc(label(f))}</td><td>${date(f.created_at)}</td><td><a href="fault-track.html?id=${encodeURIComponent(f.id)}">مشاهده</a></td></tr>`).join('')||'<tr><td colspan="6">گزارشی ثبت نشده است.</td></tr>';}
  async function loadNewFault(){
    const form=$('#newFaultForm');if(!form)return;
    const stationSelect=$('#stationName'), reporter=$('#reporterName'), banner=$('#statusBanner'),submit=form.querySelector('[type=submit]');
    try{const [sp,me]=await Promise.all([api('/stations'),api('/auth/me')]);const stations=sp.stations||[];stationSelect.innerHTML='<option value="">انتخاب جایگاه…</option>'+stations.map(s=>`<option value="${esc(s.station_id)}">${esc(s.station_name)} · ${esc(s.city_or_district||'')}</option>`).join('');const u=me.user||me;if(reporter)reporter.value=u.full_name||u.username||'';if(!stations.length){banner.style.display='block';banner.textContent='برای این حساب جایگاه فعالی ثبت نشده است.';submit.disabled=true;}}
    catch(e){banner.style.display='block';banner.textContent=e.message;submit.disabled=true;}
    const equipment=$('#equipmentCode'),platform=$('#platformSelect'),faultType=$('#faultType');let assets=[],platforms=[];
    const fill=(el,first,items)=>{el.innerHTML='';el.add(new Option(first,''));items.forEach(([text,value])=>el.add(new Option(text,value)));};
    const current=()=>assets.find(a=>String(a.id)===equipment.value);
    function showFaults(){const a=current();fill(faultType,a?'انتخاب نوع خرابی...':'ابتدا تجهیز را انتخاب کنید',a?[...(window.FAULT_TYPES[a.category_code]||[]),...window.FAULT_COMMON].map(t=>[t,t]):[]);}
    function showEquipment(){const p=platform.value;const list=assets.filter(a=>a.asset_type!=='platform'&&(!p||!a.location||a.location===p));fill(equipment,list.length?'انتخاب تجهیز...':'تجهیزی ثبت نشده است',list.map(a=>[[a.name,a.code,a.location].filter(Boolean).join(' | '),a.id]));showFaults();}
    async function loadAssets(){const hint=$('#assetHint');hint.textContent='';assets=[];if(stationSelect.value){try{const d=await api('/equipment/assets?station_id='+encodeURIComponent(stationSelect.value));assets=d.assets.filter(a=>!['INACTIVE','OUT_OF_SERVICE'].includes(a.status));}catch(err){hint.textContent=err.message;}}
      platforms=assets.filter(a=>a.asset_type==='platform').flatMap(a=>a.quantity>1?Array.from({length:a.quantity},(_,i)=>a.name+' '+(i+1)):[a.name]);
      fill(platform,platforms.length?'همه سکوها':'سکویی ثبت نشده است',platforms.map(n=>[n,n]));showEquipment();
      if(stationSelect.value&&!hint.textContent&&!assets.some(a=>a.asset_type!=='platform'))hint.textContent='مدیر جایگاه باید ابتدا تجهیزات را ثبت کند.';}
    if(stationSelect.options.length===2)stationSelect.selectedIndex=1;
    stationSelect.addEventListener('change',loadAssets);platform.addEventListener('change',showEquipment);equipment.addEventListener('change',showFaults);form.addEventListener('reset',()=>setTimeout(()=>{if(stationSelect.options.length===2)stationSelect.selectedIndex=1;loadAssets();}));window.addEventListener('focus',()=>{if(!equipment.value)loadAssets();});loadAssets();
    form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;banner.style.display='none';const data={station_id:stationSelect.value,equipment_type:current()?.name||'',description:$('#description').value.trim(),affected_area:[platform.value||current()?.location,faultType.value].filter(Boolean).join(' - '),is_safety_risk:$('#isSafetyRisk')?.checked||false};try{const result=await api('/faults',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});let linkNote='';if(equipment.value){try{await api(`/faults/${result.fault_id}/asset`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({asset_id:Number(equipment.value)})});}catch(x){linkNote=' اتصال به تجهیز انجام نشد.';}}banner.style.display='block';banner.textContent=`درخواست شماره ${fa(result.fault_id)} ثبت شد. اولویت محاسبه‌شده: ${result.priority}. درخواست برای بررسی مدیر جایگاه ارسال شد.`+linkNote;form.reset();if(reporter){const me=JSON.parse(sessionStorage.getItem('sookhtyar_user')||'{}');reporter.value=me.full_name||'';} }catch(err){banner.style.display='block';banner.textContent=err.message;}finally{submit.disabled=false;}});
  }
  async function loadNotifications(){
    const p=await api('/notifications?limit=100'),box=$('.tl');if(!box)return;
    box.innerHTML=(p.notifications||[]).map(n=>`<div class="nrow ${n.is_read?'':'un'}" data-notification="${n.id}"><div><b>${esc(n.title)}</b><small>${esc(n.message)} · ${date(n.created_at)}</small></div><span>${n.is_read?'<span class="bdg n">خوانده‌شده</span>':`<button class="bdg b" type="button" data-read="${n.id}">خواندم</button>`}</span></div>`).join('')||'<div class="empty">اعلانی برای نمایش وجود ندارد.</div>';
    box.querySelectorAll('[data-read]').forEach(btn=>btn.addEventListener('click',async()=>{btn.disabled=true;try{await api(`/notifications/${btn.dataset.read}/read`,{method:'PATCH'});await loadNotifications()}catch(e){btn.disabled=false;alert(e.message)}}));
  }
  async function loadFaultTrack(){
    const id=Number(new URLSearchParams(location.search).get('id'));if(!id)return;
    const [fp,hp]=await Promise.all([api('/faults'),api(`/faults/${id}/history`)]);const f=(fp.faults||[]).find(x=>Number(x.id)===id);if(!f)throw Error('این گزارش در دسترس حساب شما نیست.');
    const h1=$('.ph h1'),p=$('.ph p'),card=$('.two .pc h3');if(h1)h1.textContent=`پیگیری گزارش ${fa(id)}`;if(p)p.textContent=`وضعیت فعلی: ${label(f)}`;if(card)card.textContent=`${f.equipment_type} · ${f.station_name||f.station_id}`;
    const kv=$('.kv');if(kv)kv.innerHTML=`<div><span>جایگاه</span>${esc(f.station_name||f.station_id)}</div><div><span>زمان گزارش</span>${date(f.created_at)}</div><div><span>شرح خرابی</span>${esc(f.description)}</div><div><span>تعمیرکار</span>${esc(f.technician_name||'هنوز تعیین نشده')}</div><div><span>ریسک ایمنی</span>${f.is_safety_risk?'دارد':'گزارش نشده'}</div><div><span>اولویت</span>${esc(f.priority||'عادی')}</div>`;
    const timeline=$('.tl');if(timeline){const events=hp.workflow_history||[];timeline.innerHTML=events.map(e=>`<li><div>${esc(({SUBMITTED_BY_OPERATOR:'ثبت گزارش توسط اپراتور',APPROVED:'تأیید مدیر جایگاه',REJECTED:'رد درخواست',ACCEPTED:'پذیرش مأموریت توسط تعمیرکار',TECHNICIAN_UNABLE:'عدم امکان انجام مأموریت',AWAITING_CONFIRMATION:'ارسال برای تأیید نهایی',COMPLETED:'تأیید اتمام تعمیر'}[e.event_type]||e.event_type))}<small>${date(e.created_at)}${e.reason?' · '+esc(e.reason):''}</small></div></li>`).join('')||'<li><div>هنوز رویدادی ثبت نشده است.</div></li>';}
  }
  const path=location.pathname;
  if(path.endsWith('/dashboard.html'))loadDashboard().catch(e=>{console.error(e);const host=$('.content');if(host){const p=document.createElement('p');p.textContent=e.message||'بارگذاری اطلاعات ناموفق بود.';p.style.color='#b42318';host.prepend(p);}});
  if(path.endsWith('/faults.html'))loadFaults().catch(e=>{const host=$('.content');if(host){const p=document.createElement('p');p.textContent=e.message||'بارگذاری گزارش‌ها ناموفق بود.';p.style.color='#b42318';host.prepend(p);}});
  if(path.endsWith('/new-fault.html'))loadNewFault();
  if(path.endsWith('/notifications.html')||path.endsWith('/notif-history.html'))loadNotifications().catch(e=>console.error(e));
  if(path.endsWith('/fault-track.html'))loadFaultTrack().catch(e=>{const p=$('.ph p');if(p)p.textContent=e.message;});
})();
