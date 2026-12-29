'use strict'
const $ = id => document.getElementById(id)
const icons = {
  refresh:'M20 11a8 8 0 1 0-2 6M20 5v6h-6',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  down:'M3 15v4a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-4M12 3v12m-5-5 5 5 5-5',
  decode:'M8 6l-6 6 6 6m8-12 6 6-6 6M14 3l-4 18',
  adjust:'M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z',
  focus:'M3 8V4a1 1 0 0 1 1-1h4m8 0h4a1 1 0 0 1 1 1v4m0 8v4a1 1 0 0 1-1 1h-4M8 21H4a1 1 0 0 1-1-1v-4M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  cross:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6',
  trend:'M3 3v18h18M6 15l5-6 4 3 6-8m-5 0h5v5',
  cloud:'M6 18a5 5 0 0 1 0-10 6 6 0 0 1 11.5 1A4.5 4.5 0 0 1 18 18M12 12v9m-3-3 3 3 3-3',
  radio:'M8 8a6 6 0 0 0 0 8m8 0a6 6 0 0 0 0-8M5 5a10 10 0 0 0 0 14m14 0a10 10 0 0 0 0-14M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 14v7',
  file:'M5 3h9l5 5v13H5zM13 3v6h6M9 13h6m-6 4h5',
  up:'M3 15v4a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-4M12 15V3m-5 5 5-5 5 5',
  next:'M9 6l6 6-6 6',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3',
  check:'M5 12l5 5L20 7',
}
const icon = key => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[key]}"/></svg>`
const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num = n => n == null ? '—' : n.toLocaleString('en-US')
const when = (s, format) => s ? new Date(s*1000).toLocaleString('en-GB', {timeZone:'UTC', ...format}) : '—'
const date = s => when(s,{day:'2-digit',month:'short',year:'numeric'})
const clock = s => when(s,{hour:'2-digit',minute:'2-digit',second:'2-digit'})
const full = s => s ? date(s)+' · '+clock(s)+' UTC' : '—'
const duration = s => s == null ? '—' : s >= 60 ? Math.floor(s/60)+'m '+Math.floor(s%60)+'s' : (s<0.1 ? s.toFixed(2) : s.toFixed(1))+'s'
function bytes(b) {
  if (!b) return '0 B'
  const i = Math.max(0, Math.min(4, Math.floor(Math.log10(b)/3)))
  return +(b / 1000**i).toFixed(i===4?2:1)+' '+['B','KB','MB','GB','TB'][i]
}
const badge = status => {
  const tone = status==='Succeeded' ? 'good' : status==='Failed' ? 'bad' : status==='Running' ? 'blue' : 'warn'
  return `<span class="badge ${tone}">${status==='Succeeded'?icon('check'):''}${esc(status)}</span>`
}
const levels = [
  ['0','Raw telemetry','down'],['0.5','Decoded data','decode'],['1','Calibration','adjust'],
  ['2','Deconvolution','focus'],['3','Alignment','cross'],['4','CME tracking','trend']
]
const jobs = {
 'uhf-s3':['UHF collection','cloud',c=>`${num(c.downloaded)} new · ${num(c.versions_seen)} versions seen`,'Daily collection from S3. Counts reflect the last successful scan.'],
 'satnogs':['SatNOGS','radio',c=>`${num(c.accepted)} accepted · ${num(c.rejected)} rejected`,'Daily telemetry collection and archiving. Counts cover all stored receipts.'],
 'dropbox-metadata':['Dropbox metadata','file',c=>`${num(c.files)} local files`,'Daily pull of versioned metadata. Counts cover the local metadata directory.'],
 'dropbox-products':['Dropbox products','up',c=>`${num(c.pending)} pending · ${num(c.completed)} completed`,'Uploads queued batches on completion and retries every 15 minutes. The next trigger shown is the retry timer.']
}
let data, error, busy=false, timer, page=0
const historyView = () => location.hash==='#runs'
$('refresh').innerHTML = icon('refresh')+'Refresh'
$('clock').innerHTML = icon('clock')

function stages() {
  const running = data.runs.filter(r=>r.status==='Running'||r.status==='Starting')
  const label = running.length ? running.length+(running.length===1?' active run':' active runs') : 'No active runs reported'
  $('stages').innerHTML = `<div class="section-title"><h2>Processing levels</h2><span class="muted">${data.levels.length?label:'Inventory unavailable'}</span></div>
  <div class="pipeline">${levels.map(([level,name,symbol],i)=>{
    const entry = data.levels[i]
    const active = running.some(r=>r.kind==='make_level'+level.replace('.','_'))
    return `<button data-level="${i}" class="stage ${active?'running':entry?.count?'filled':''}">
      <span class="symbol">${icon(symbol)}</span>
      <span class="level">Level ${level}</span><strong>${name}</strong>
      <span class="count">${active ? 'Running · ' : ''}${entry ? num(entry.count)+(entry.count===1?' file':' files'):'Unavailable'}</span></button>`
  }).join('')}</div>`
}
function services() {
  const items = data.services || []
  const active = items.filter(x=>x.timer==='active').length
  $('jobs').innerHTML = `<div class="section-title"><h2>Scheduled services</h2>
   <span class="${active===4?'good':'warn'}">${items.length?active+' / 4 timers active':'Unavailable'}</span></div>
   <div class="jobrow captions"><span>Service</span><span>Result</span><span>Last run <small>UTC</small></span><span>Next run <small>UTC</small></span></div>`+
    items.map((s,i)=>{
      const [name,symbol,summary] = jobs[s.name]
      return `<button class="jobrow" data-job="${i}"><span class="info"><span class="tile">${icon(symbol)}</span>
        <span><strong>${name}</strong><small>${s.counts ? summary(s.counts):'Counts unavailable'}</small></span></span>
        <span>${badge(s.issues.length && s.status==='Succeeded'?'Review':s.status)}</span>
        <span class="time">${clock(s.last)}<small>${date(s.last)}</small></span>
        <span class="time">${clock(s.next)}<small>${date(s.next)}</small></span>${icon('next')}</button>`
    }).join('')
}
function node() {
  const h = data.host
  const uptime = Math.floor(h.uptime/86400)+'d '+Math.floor(h.uptime%86400/3600)+'h '+Math.floor(h.uptime%3600/60)+'m'
  function metric(name, amount, detail, tone) {
    return `<div class="metric"><div><span>${name}</span><span>${detail||''}</span><b>${amount==null?'—':+amount.toFixed(1)+'%'}</b></div>
    <progress class="${tone}" max="100" value="${amount||0}" aria-label="${name}"></progress></div>`
  }
  const used = (name,val,tone)=>metric(name,val?100*(1-val.free/val.total):null,
    val?bytes(val.total-val.free)+' / '+bytes(val.total):'',tone)
  $('node').innerHTML = `<div class="section-title"><h2>Jetson health</h2><span class="temperature">${h.temp==null?'—':h.temp.toFixed(1)+' °C'}</span></div>
    <div class="machine">${icon('cpu')}<strong>AGX Orin</strong><span>Up ${uptime}</span></div>
    ${metric('CPU',h.cpu,'','mint')}${metric('GPU',h.gpu,'','mint')}${used('Memory',h.memory,'sky')}
    ${used('Data NVMe',h.data,'gold')}${used('System',h.system,'gold')}`
}
function historyList() {
  const all = historyView()
  const query = $('search').value.trim().toLowerCase()
  const rows = all ? data.runs.filter(r=>
    (!$('scope').value||r.scope===$('scope').value) && (!$('status').value||r.status===$('status').value)
    && [r.kind,r.folder,r.id,r.version].join(' ').toLowerCase().includes(query)) : data.runs.slice(0,5)
  $('runTitle').textContent = all ? num(rows.length)+' matching runs' : 'Recent runs'
  $('showRuns').hidden = all
  document.querySelector('.filters').hidden = !all
  page = Math.max(0,Math.min(page,Math.ceil(rows.length/20)-1))
  $('runList').innerHTML = rows.length ? `<div class="runrow captions"><span>Run folder</span><span>Source</span><span>Started <small>UTC</small></span><span>Duration</span><span>Outputs</span><span>Result</span></div>`+
    rows.slice(page*20,page*20+20).map(r=>`<button class="runrow" data-run="${data.runs.indexOf(r)}">
      <span><strong>${esc(r.folder.split('/').pop())}</strong><small>${esc(r.kind)}</small></span><span>${esc(r.scope)}</span>
      <span class="time">${date(r.started)}<small>${clock(r.started)}</small></span>
      <span>${duration(r.seconds)}</span><span>${num(r.outputs)}</span><span>${badge(r.status)}</span>${icon('next')}</button>`).join('')+
    (rows.length>20?`<div class="pages"><button data-step="-1" ${!page?'disabled':''}>Previous</button> Page ${page+1} of ${Math.ceil(rows.length/20)} <button data-step="1" ${(page+1)*20>=rows.length?'disabled':''}>Next</button></div>`:'')
    : '<p>No matching run manifests.</p>'
}
function detail(type, i) {
  let title, note, pairs
  if (type==='level') {
    const entry=data.levels[i]
    title='Level '+levels[i][0]+' · '+levels[i][1]
    note=i===0?'Raw delivery files by source. These include replays and ground tests. File counts do not indicate a processing backlog.':'Files in the managed product directory, excluding test folders and temporary files.'
    pairs=entry?[['Files',num(entry.count)],['Total size',bytes(entry.size)],
      ...Object.entries(entry.groups).map(([k,v])=>[k,num(v.count)+' files · '+bytes(v.size)+' · '+full(v.updated)])]:[['Inventory','Unavailable']]
  } else if (type==='job') {
    const j=data.services[i]
    title=jobs[j.name][0]
    note=[...j.issues,jobs[j.name][3]].join('. ')
    pairs=[['Unit','suncet-'+j.name+'.service'],['State',j.state],['Status',j.status],['Result',j.result],['Exit code',j.code],['Timer',j.timer],
      ...(j.name==='dropbox-products'?[['Upload watcher',j.watch]]:[]),['Last exit',full(j.last)],['Next trigger',full(j.next)],
      ...Object.entries(j.counts||{}).map(([k,v])=>[k.replaceAll('_',' '),num(v)])]
  } else {
    const r=data.runs[i]
    title=r.kind
    note=r.status==='Unconfirmed'?'This manifest has no final result after 24 hours. The process may have stopped.':'Outputs count files created or changed during the run.'
    pairs=[['Status',r.status],['Source',r.scope],['Started',full(r.started)],['Duration',duration(r.seconds)],['Inputs',r.inputs],['Outputs',r.outputs],['Schema version',r.version||'—'],['Run ID',r.id],['Folder',r.folder],...(r.error?[['Error type',r.error]]:[])]
  }
  $('detail').innerHTML=`<h2 id="title">${esc(title)}</h2><p>${esc(note)}</p><dl>${pairs.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl><small>Snapshot · ${full(data.sampled)}</small>`
  $('details').showModal()
}
function render() {
  const all=historyView()
  $('heading').textContent=all?'Run history':'Pipeline overview'
  document.querySelectorAll('nav a').forEach((a,i)=>a.classList.toggle('current',i===Number(all)))
  $('overview').hidden=all||!data
  $('history').hidden=!data
  $('loading').hidden=!!data||!!error
  const stale=data && (Date.now()/1000-data.sampled > Number($('interval').value||60)*2+25)
  $('link').textContent=error?'Disconnected':stale?'Stale':data?'Connected':'Connecting'
  $('link').className=error?'bad':stale?'warn':data?'good':''
  $('source').textContent=data ? data.host.host+'  /  '+(error||stale?'Last snapshot ':'Updated ')+full(data.sampled) : error?'No snapshot available':'Reading Jetson telemetry…'
  const warnings=[...(error?[error]:[]),...(data?.warnings||[])]
  if(data) {
    const latest = data.runs.find(r=>r.scope==='Pipeline')
    if(latest && ['Failed','Unconfirmed'].includes(latest.status))
      warnings.push('Latest pipeline run · '+latest.kind+' · '+latest.status+' · '+full(latest.started))
    for(const k of ['system','data']) {
      const disk=data.host[k]
      if(disk && disk.status!=='Normal') warnings.push(k+' volume · '+disk.status+' storage status · '+bytes(disk.free)+' free')
    }
    for(const j of data.services||[]) {
      if(!['Succeeded','Running'].includes(j.status)||j.issues.length)
        warnings.push(jobs[j.name][0]+' · '+[j.status,...j.issues].join(' · '))
    }
    stages()
    services()
    node()
    historyList()
  }
  $('warnings').innerHTML=warnings.map(w=>'<div>'+esc(w)+'</div>').join('')
}
function schedule() {
  clearTimeout(timer)
  const seconds=Number($('interval').value)
  if(seconds) timer=setTimeout(refresh, seconds*1000)
}
async function refresh() {
  if(busy) return
  busy=true
  $('refresh').disabled=true
  try {
    const response=await fetch('/api/status',{signal:AbortSignal.timeout(30000)})
    if(!response.ok) throw Error()
    const result=await response.json()
    data=result.data||data
    error=result.error
  } catch {
    error='Dashboard server unavailable. Check that dashboard.py is running.'
  } finally {
    busy=false
    $('refresh').disabled=false
    schedule()
    render()
  }
}
document.addEventListener('click',event=>{
  const b=event.target.closest('button')
  if(!b) return
  for(const type of ['level','job','run']) if(type in b.dataset) detail(type,+b.dataset[type])
  if(b.dataset.step) {page+=Number(b.dataset.step);historyList();window.scrollTo(0,0)}
})
$('details').addEventListener('click',e=>{if(e.target===$('details')) $('details').close()})
$('refresh').onclick=refresh
$('interval').onchange=()=>{schedule();render()}
for(const name of ['scope','status','search']) $(name).oninput=()=>{page=0;historyList()}
window.onhashchange=()=>{page=0;render();window.scrollTo(0,0)}
document.addEventListener('visibilitychange',()=>{if(!document.hidden && Number($('interval').value)) refresh()})
setInterval(()=>{if(data && $('link').textContent==='Connected' && Date.now()/1000-data.sampled>Number($('interval').value||60)*2+25)render()},5000)
render()
refresh()
