const $=id=>document.getElementById(id);
let files=[],queueAll=[],running=false;
const AB=new Set(['real_fail','syntax_error','timeout','network_blocked','needs_live_review']);
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function api(path,opt){const r=await fetch(path,opt);return r.json()}
async function refresh(){
  const [s,f,q,t]=await Promise.all([api('/api/status'),api('/api/files'),api('/api/queue'),api('/api/trend?days=7')]);
  $('avgHealth').textContent=s.avg_health??'—';
  $('avgHealth').style.color=s.avg_health<50?'#ff7b6b':s.avg_health<75?'#fbbf24':'#f6e27a';
  $('heroStates').textContent=`正常 ${s.pass+s.no_selftest} / 总数 ${s.total} · 疑似异常 ${s.suspected??0} · 确认故障 ${s.confirmed_fault??0} · 恢复观察 ${s.recovery_observe??0} · 队列待修 ${s.queue_pending} · 待确认 ${s.pending_confirm??0}`;
  const rt=s.runtime||{};
  $('runtime').innerHTML=`<span class="dot ok"></span>${esc(rt.service_label||'服务运行中')} · ${esc(rt.collecting_label||'')} · 自动修复：${esc(rt.auto_repair||'')} · 队列待处理 ${rt.queue_active??s.queue_pending}（待修 ${rt.queue_pending??s.queue_pending}+观察 ${rt.queue_observe??0}）<br>最后检测 ${esc(rt.last_checked_at||'—')} · 最后同步 ${esc(rt.last_sync_at||'—')} · 巡查 ${esc(rt.patrol_schedule||'每日 09:40')} · 页面每 30 秒自动刷新 · 服务器时间 ${esc(s.server_time||'')}`;
  $('alerts').innerHTML=(s.alerts||[]).length?s.alerts.map(a=>
    `<div class="alert ${esc(a.level)}">⚠ ${esc(a.message)}（阈值 ${esc(a.threshold)}）</div>`).join('')
    :'<div class="alert ok">无预警：健康分、队列与连续失败均在阈值内。</div>';
  renderTrend(t.trend||[]);renderAnalytics(t.trend||[]);
  files=f.files;queueAll=q.queue;running=!!(s.progress&&s.progress.running);
  fillSel('srcSel',s.by_source);fillSel('contentSel',s.by_content);
  $('catCounts').innerHTML='来源（点击筛选）：'+Object.entries(s.by_source||{}).map(([k,v])=>
      `<button class="chip" data-src="${esc(k)}">${esc(k)} ${v}</button>`).join(' ')
    +'<br>内容（点击筛选）：'+Object.entries(s.by_content||{}).map(([k,v])=>
      `<button class="chip" data-content="${esc(k)}">${esc(k)} ${v}</button>`).join(' ');
  const cards=[['总数',s.total,''],['正常/总数',(s.pass+s.no_selftest)+'/'+s.total,'good'],['异常',s.abnormal,'bad'],['隔离',s.quarantine??0,'warn'],
    ['已知挂',s.known_down,'warn'],['待定性',s.needs_live_review,'warn'],
    ['环境拦',s.network_blocked,'warn'],['无自测',s.no_selftest,''],['未检测',s.unknown,''],
    ['待确认',s.pending_confirm??0,'warn'],['疑似异常',s.suspected??0,'warn'],['确认故障',s.confirmed_fault??0,'bad'],['队列待处理',s.queue_active??s.queue_pending,'bad']];
  $('cards').innerHTML=cards.map(c=>`<div class="card ${c[2]}"><b>${c[1]}</b><span>${c[0]}</span></div>`).join('');
  const p=s.progress||{};
  if(p.running){$('progress').classList.remove('hidden');
    $('progress').textContent=`检测进行中（${p.mode||''}）：正在测 ${p.current||'…'}，完成 ${p.done}/${p.total}`;}
  else $('progress').classList.add('hidden');
  ['btnAll','btnAb','btnQuick'].forEach(id=>$(id).disabled=running);
  const th=s.alert_thresholds||{};
  $('settingsBody').innerHTML=`<div class="qrow">预警阈值（config.json 的 alert_thresholds 可改）：平均健康分 &lt; ${esc(th.health_min)} 预警 · 队列待处理 &gt; ${esc(th.queue_active_max)} 预警 · 单文件连续失败 ≥ ${esc(th.consecutive_failures_min)} 预警 · 确认故障 &gt; ${esc(th.confirmed_fault_max)} 预警<br>巡查：每日 09:40 Asia/Shanghai（拉取纯净/全量配置查新、轮转检测、修复双回传）· 只监控影视 py · 铁律：不修改文件名、原路径直接覆盖回传</div>`;
  fillQueueCats();render();renderQueue();
}
function fillSel(id,counts){
  const el=$(id),cur=el.value;
  el.innerHTML='<option value="">'+(id==='srcSel'?'全部来源':'全部内容')+'</option>'
    +Object.entries(counts||{}).map(([k,v])=>`<option value="${esc(k)}">${esc(k)} (${v})</option>`).join('');
  el.value=cur;
}
function render(){
  const kw=$('q').value.trim().toLowerCase(),only=$('onlyAb').checked;
  const src=$('srcSel').value,content=$('contentSel').value;
  const rows=files.filter(f=>(!src||f.source_category===src)&&(!content||f.content_category===content)
    &&(!kw||(f.name+' '+(f.display_name||'')+' '+(f.rel_path||'')).toLowerCase().includes(kw))
    &&(!only||AB.has(f.category)));
  $('list').innerHTML=rows.length?rows.map(f=>`<div class="row">
    <span class="name">${esc(f.display_name||f.name)}.py</span>
    <span class="badge cat">${esc(f.source_category||'现有')}·${esc(f.content_category||'影视')}</span>
    <span class="badge health ${f.health_score<50?'low':f.health_score<75?'mid':''}" title="健康分=成功率50+最新状态30+耗时稳定性20">健康分 ${f.health_score}</span>
    <span class="badge ${esc(f.state)}">${esc(f.state_label)}</span>
    <span class="badge verdict-${esc(f.verdict||'observe')}" title="${esc(f.verdict_basis||'')}">${esc(f.verdict_label||'待观察')}${f.confidence!=null?' · 可信度'+f.confidence:''}</span>
    ${f.tester_category?`<span class="badge tester" title="${esc(f.tester_basis||'')}">测试器复核·${esc(f.tester_category)}</span>`:''}
    <span class="badge ${esc(f.category)}">${esc(f.category_label)}</span>
    ${f.queue_status?`<span class="badge unknown">队列:${esc(f.queue_status)}</span>`:''}
    <span class="acts">
      <button ${running||f.quarantine?'disabled':''} data-act="check" data-name="${esc(f.name)}">检测</button>
      <button ${running||f.quarantine?'disabled':''} data-act="repair" data-name="${esc(f.name)}">自动修复</button>
      <button data-act="log" data-name="${esc(f.name)}">日志</button></span>
    <div class="meta">最近检测：${esc(f.last_checked_at||'—')} · 耗时：${f.last_duration??'—'}s ·
      成功率：${f.success_rate==null?'—':Math.round(f.success_rate*100)+'%'} · 平均耗时：${f.avg_duration??'—'}s · P95：${f.p95_duration??'—'}s · 连续失败：${f.consecutive_failures}<br>${esc(f.detail||'')}</div>
    <div class="diag">诊断：${esc(f.diagnosis||'')}；建议：${esc(f.suggestion||'')}</div>
    <div class="meta">判定依据：${esc(f.verdict_basis||'—')}${(f.attempts_detail||[]).length?'<br>检测记录：'+f.attempts_detail.map(a=>`第${a.attempt}次 ${esc(a.at)} ${esc(a.category_label||a.category)}`).join(' · '):''}</div>
  </div>`).join(''):'<p>没有符合条件的文件。</p>';
}
function renderTrend(tr){
  if(!tr.length||tr.every(x=>!x.total)){$('trend').innerHTML='<p class="note">暂无趋势数据（跑过检测后生成）。</p>';return;}
  const max=Math.max(1,...tr.map(x=>x.total));
  $('trend').innerHTML=tr.map(x=>{const h=Math.round(x.total/max*62);const fh=x.total?Math.round(x.fail/x.total*h):0;
    return `<div class="tcol"><div>${x.pass}/${x.total}</div><div class="tbar" style="height:${h}px"><i style="height:${fh}px"></i></div><div>${esc(x.date.slice(5))}</div></div>`}).join('');
}
function pct(v){return v==null?'暂无':Math.round(v*100)+'%'}
function renderAnalytics(tr){
  if(!tr.length){$('analyticsBody').innerHTML='<p class="note">暂无数据。</p>';return;}
  $('analyticsBody').innerHTML='<table class="atable"><tr><th>日期</th><th>正常/总数</th><th>每日正常率</th><th>异常数量</th><th>自动修复成功率</th></tr>'
    +tr.map(x=>`<tr><td>${esc(x.date)}</td><td>${x.pass}/${x.total}</td><td>${pct(x.normal_rate)}</td><td>${x.abnormal??x.fail}</td><td>${pct(x.repair_success_rate)}${x.repair_total?`（${x.repair_ok}/${x.repair_total}）`:''}</td></tr>`).join('')
    +'</table><p class="note">历史统计口径：每天取每个文件最后一次检测；无检测/无修复的日期如实显示暂无，不补造数据。</p>';
}
function fillQueueCats(){
  const el=$('queueCat'),cur=el.value;
  const cats=[...new Set(queueAll.map(x=>x.category))];
  el.innerHTML='<option value="">全部异常类型</option>'+cats.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('');
  el.value=cur;
}
function renderQueue(){
  const kw=$('queueQ').value.trim().toLowerCase(),st=$('queueStatus').value,
        cat=$('queueCat').value,sort=$('queueSort').value;
  let rows=queueAll.filter(x=>(!st||x.status===st)&&(!cat||x.category===cat)
    &&(!kw||(x.name+' '+(x.evidence||'')).toLowerCase().includes(kw)));
  if(sort==='first_seen')rows.sort((a,b)=>(a.first_seen||'').localeCompare(b.first_seen||''));
  else if(sort==='name')rows.sort((a,b)=>a.name.localeCompare(b.name));
  else rows.sort((a,b)=>(b.last_seen||'').localeCompare(a.last_seen||''));
  const label={pending_agent:'待修复',observe:'观察',resolved_auto:'已自动销项',done:'已销项'};
  $('queue').innerHTML=`<p class="note">共 ${rows.length} 条（队列总计 ${queueAll.length} 条）</p>`+(rows.length?rows.map(x=>`<div class="qrow">
    <b>${esc(x.name)}</b> <span class="badge ${x.status==='pending_agent'?'real_fail':x.status==='observe'?'network_blocked':'pass'}">${esc(label[x.status]||x.status)}</span>
    <span class="badge unknown">${esc(x.category)}</span><br>
    <small>首次异常 ${esc(x.first_seen)} · 最近异常 ${esc(x.last_seen)}${x.note?' · '+esc(x.note):''}</small>
    <details><summary>错误日志详情</summary><pre>${esc(x.evidence||'无')}</pre></details></div>`).join('')
    :'<p>没有符合条件的队列项。</p>');
}
async function post(path,body){const r=await api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(r.error)alert(r.error);await refresh();}
window.checkOne=n=>post('/api/check',{name:n});
window.repairOne=n=>{if(confirm('对 '+n+' 执行自动修复？改文件前会先备份，变差自动回滚。'))post('/api/repair',{name:n})};
window.showLog=async n=>{
  const h=await api('/api/history?name='+encodeURIComponent(n));
  $('mtitle').textContent=n+' 历史 / 日志';
  let t='';
  for(const r of h.runs)t+=`[${r.started_at}] ${r.category} ${r.duration}s (${r.mode}) ${r.detail}\n${r.output_tail||''}\n---\n`;
  for(const r of h.repairs)t+=`[修复 ${r.created_at}] ${r.action} -> ${r.result} 备份:${r.backup_path||'-'} ${r.detail||''}\n`;
  $('mbody').textContent=t||'暂无记录';$('modal').classList.remove('hidden');};
$('close').onclick=()=>$('modal').classList.add('hidden');
$('modal').onclick=e=>{if(e.target.id==='modal')$('modal').classList.add('hidden')};
$('btnAll').onclick=()=>{if(confirm('串行全量检测全部文件？可能需要较长时间。'))post('/api/check',{all:true})};
$('btnAb').onclick=()=>post('/api/check',{only_abnormal:true});
$('btnQuick').onclick=()=>post('/api/check',{all:true,quick:true});
$('q').oninput=render;$('onlyAb').onchange=render;
$('srcSel').onchange=render;$('contentSel').onchange=render;
$('queueQ').oninput=renderQueue;$('queueStatus').onchange=renderQueue;
$('queueCat').onchange=renderQueue;$('queueSort').onchange=renderQueue;
$('catCounts').onclick=e=>{const b=e.target.closest('button.chip');if(!b)return;
  if(b.dataset.src)$('srcSel').value=b.dataset.src;
  if(b.dataset.content)$('contentSel').value=b.dataset.content;
  render();document.getElementById('files').scrollIntoView({behavior:'smooth'});};
$('list').onclick=e=>{const b=e.target.closest('button[data-act]');if(!b)return;
  if(b.dataset.act==='check')checkOne(b.dataset.name);
  else if(b.dataset.act==='repair')repairOne(b.dataset.name);
  else showLog(b.dataset.name);};
refresh();setInterval(refresh,30000);
