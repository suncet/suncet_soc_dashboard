'use strict'
const $ = id => document.getElementById(id)
const local = ['127.0.0.1','localhost'].includes(location.hostname)
const source = local ? 'feed/' : 'https://raw.githubusercontent.com/suncet/suncet_soc_dashboard/feed/'
const archive = 'https://lasp.colorado.edu/data/store/suncet/'
const escapeText = value => String(value ?? '—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const epoch = () => Math.floor(Date.now()/1000)
const isoDay = ts => new Date(ts*1000).toISOString().slice(0,10)
const clock = t => t ? new Date(t*1000).toISOString().slice(11,19) : '—'
const stamp = t => t ? isoDay(t)+' · '+clock(t)+' UTC' : '—'
const elapsed = s => s<60?s+'s':s<3600?Math.floor(s/60)+'m '+s%60+'s':s<86400?Math.floor(s/3600)+'h '+Math.floor(s%3600/60)+'m':Math.floor(s/86400)+'d '+Math.floor(s%86400/3600)+'h'
const duration = r => r.end ? elapsed(r.end-r.start) : r.status==='Processing'?'Running':'—'
const selectedDay = () => Date.parse($('day').value+'T00:00:00Z')/1000
const historyMode = () => location.hash==='#history'
const types = {
  'On schedule':['ok','✓'],Decoded:['ok','✓'],Processed:['ok','✓'],Polling:['active','●'],
  Rejected:['bad','×'],'Timer off':['bad','×'],Overdue:['bad','!'],'No data':['planned','○'],
  'No match':['wait','?'],'Test only':['wait','!'],Pending:['wait','…'],
  Succeeded:['ok','✓'],Partial:['wait','!'],Failed:['bad','×'],Processing:['active','●'],Queued:['planned','○'],Planned:['planned','○'],Received:['active','↓'],Unconfirmed:['wait','?'],Cancelled:['planned','–'],Awaiting:['wait','…']}
const tone = status => types[status]||['wait','?']
function badge(status) {
  const [color,mark]=tone(status)
  return '<span class="status '+color+'"><i>'+mark+'</i>'+escapeText(status)+'</span>'
}
let state,problem='',page=0,dayMode='today',checking=false
let frames=[],position=0,playback=null
const passFor = r => state.passes.find(p=>p.id===r.passId)
const matching = p => state.runs.filter(r=>r.passId===p.id)
const versions = {software:'Pipeline software',schema:'Level 0.5 schema',bus:'Bus version',csie:'CSIE version',dsps:'Dual SPS version',metadata:'Metadata',data:'Data release',calibration:'Calibration',psf:'PSF ID'}
const runLabel = r => r.passId || ({Named:'Custom run',Test:'Test run'}[r.scope] || r.scope)
const runSources = {
  Named:'This run used a dedicated processing folder. Its private folder name is omitted.',
  Test:'This run used test data or a synthetic input.',
  Pipeline:'This run used the standard pipeline folders.',
  Benchmark:'This run measured pipeline performance.'
}
const numImages = r => {
  const expected=passFor(r)?.expected
  return r.images.toLocaleString('en-US')+(expected!=null?' / '+expected:'')
}
function health(){
  $('clock').textContent=stamp(epoch())
  const age=state ? epoch()-state.heartbeat : null
  let color='ok',title='Jetson reporting'
  if(problem){color='bad';title='Status feed unreachable'}
  else if(age===null){color='wait';title='Checking Jetson heartbeat…'}
  else if(age < -60){color='bad';title='Clock mismatch · check report time'}
  else if(age>=900){color='bad';title='Jetson report overdue · check SOC connection'}
  else if(age>=600){color='wait';title='Jetson heartbeat delayed'}
  $('beat').className='beat '+color
  $('health').textContent=title
  $('age').textContent=age===null?'':elapsed(Math.max(0,age))+' ago'
  $('sample').textContent=state?'Last report '+stamp(state.heartbeat)+(color!=='ok'?' · Displaying last known data':''):problem||'Waiting for the first report'
  document.title=(color==='bad'?'⚠ ':'')+'SunCET Science Operations Center Dashboard'
}
function drawVersions(){
  const v=state.versions
  const values=['software','schema','bus','csie','dsps','metadata'].map(key=>[versions[key],v[key]])
  $('versions').hidden=false
  $('versionList').innerHTML=values.map(([k,val])=>'<div class="ver"><small>'+k+'</small><b>'+escapeText(val||'Unreported')+'</b></div>').join('')
  $('versionNote').textContent='Jetson test-processing defaults'+(v.calibration?' · Calibration '+v.calibration:'')
}
function passStatus(p){
  if(p.cancelled)return 'Cancelled'
  const runs=matching(p)
  if(runs.length)return runs[0].status
  if(p.received)return 'Received'
  return epoch()<p.end?'Planned':'Awaiting'
}
function stationName(key){
  return key==='satnogs'?'SatNOGS':'LASP UHF ground network'
}
function drawCollectors(){
  $('collectors').innerHTML=['satnogs','uhf'].map(key=>{
    const s=state.telemetry?.[key]
    const radio=key==='satnogs'
    const link=radio?'<a href="https://dashboard.satnogs.org/d/eg1ifgcjtq77kf/suncet" target="_blank" rel="noopener">Public dashboard ↗</a>':''
    const title='<span class="stationTitle"><b>'+stationName(key)+'</b>'+link+'</span>'
    const available=s&&s.collector!=='Unavailable'
    const summary=!available?'Awaiting collector data':radio?
      s.decoded+' of '+s.total+' receipts decoded':
      s.processed+' of '+s.total+' files verified · '+s.testOnly+' test only'
    const fields=[[radio?'Latest reception':'Latest delivery',s?.source],
      ['Last database entry',s?.stored],['Last successful poll',s?.pull]]
    return '<div class="panel station">'+
      '<span class="pair">'+title+badge(s?.collector||'Unavailable')+'</span>'+
      '<button class="stationDetail" data-station="'+key+'" aria-label="'+stationName(key)+' collection details">'+
      '<span class="times">'+fields.map(([key,value])=>'<span><small>'+key+'</small>'+stamp(value)+'</span>').join('')+'</span>'+
      '<span class="resultline"><small>Latest data</small>'+badge(s?.status||'Unknown')+
      '<span class="summary">'+summary+'</span><span class="chev">›</span></span></button></div>'
  }).join('')
}
function showStation(key){
  const s=state.telemetry?.[key]
  const radio=key==='satnogs'
  if(!s||s.collector==='Unavailable'){
    show(stationName(key),'No collector database was available in this report.')
    return
  }
  let text=badge(s.collector)+facts([['Last successful poll',stamp(s.pull)],['Daily poll','00:00 UTC'],
    [radio?'Latest reception':'Latest delivery',stamp(s.source)],['Last database entry',stamp(s.stored)],
    ['Latest data',s.status]])
  text+='<h3>All retained '+(radio?'receipts':'deliveries')+'</h3>'
  if(radio){
    text+=facts([['Decoded',s.decoded],['Rejected',s.rejected],['Pending',s.total-s.decoded-s.rejected]])
    text+='<small>Reception is the SatNOGS frame timestamp. The Jetson records new receipts locally and decodes the beacons during collection. Duplicate pulls leave the entry time unchanged.</small>'
  }else{
    text+=facts([['Level 0.5 verified',s.processed],['Test runs only',s.testOnly],['No verified success',s.total-s.processed-s.testOnly]])
    text+='<small>Delivery is the source object modification time. The database entry is the latest local ingest receipt. Processing requires matching file contents in a successful Level 0.5 or pipeline run after receipt. Test-only matches are counted separately.</small>'
    const matches=state.runs.filter(r=>s.runs.includes(r.id))
    if(matches.length)text+='<h3>Latest delivery · processing runs</h3>'+matches.map(attempt).join('')
  }
  show(stationName(key),text)
}
const DAY=86400
const windowStart=()=>selectedDay()-DAY
const withinWindow=t=>t>=windowStart()&&t<windowStart()+3*DAY
function eventsForWindow(){
  return [...state.passes.filter(p=>withinWindow(p.start)).map(p=>({t:p.start,p,status:passStatus(p)})),
          ...state.runs.filter(r=>withinWindow(r.start)).map(r=>({t:r.start,r,status:r.status}))]
          .sort((a,b)=>a.t-b.t)
}
let groups=[]
function dayRail(start,events){
  const today=isoDay(start)===isoDay(epoch())
  let html='<div class="daycell'+(today?' currentday':'')+'"><b>'+isoDay(start)+(today?' · Today':'')+'</b><div class="scale">'
  for(let h=0;h<=24;h+=6)html+='<span class="tick" style="left:'+h/24*100+'%">'+String(h).padStart(2,'0')+'</span>'
  const offset=(epoch()-start)/864
  if(today)html+='<span class="now" style="left:'+offset+'%">'+clock(epoch()).slice(0,5)+'</span>'
  const width=$('rail').clientWidth
  const gap=DAY*36/Math.max(150,(width<690?width:width/3)-48)
  const clusters=[]
  for(const event of events){
    if(event.t<start||event.t>=start+DAY)continue
    if(clusters.length&&event.t-clusters.at(-1)[0].t<gap)clusters.at(-1).push(event)
    else clusters.push([event])
  }
  for(const g of clusters){
    const i=groups.push(g)-1
    const worst=['Failed','Partial','Unconfirmed','Awaiting','Processing','Received','Succeeded'].find(s=>g.some(e=>e.status===s))||g[0].status
    const label=stamp(g[0].t)+' · '+g.length+(g.length===1?' event':' events')+' · '+worst
    html+='<button data-group="'+i+'" aria-label="'+label+'" title="'+label+'" class="mark '+tone(worst)[0]+'" style="left:'+((g[0].t-start)/864)+'%">'+(g.length>1?g.length:tone(worst)[1])+'</button>'
  }
  return html+'</div></div>'
}
function drawTimeline(){
  if(!state||historyMode())return
  const start=windowStart()
  const recent=state.runs[0]
  $('latest').disabled=!recent
  $('today').classList.toggle('selected',dayMode==='today')
  $('latest').classList.toggle('selected',dayMode==='latest')
  const events=eventsForWindow()
  groups=[]
  $('rail').innerHTML=[0,1,2].map(n=>dayRail(start+n*DAY,events)).join('')
  const passes=events.filter(e=>e.p).map(e=>e.p)
  const runs=events.filter(e=>e.r)
  $('lineCaption').textContent='72 hours · UTC · '+(state.schedule?passes.length+' X-band passes':'Pass schedule unavailable')+' · '+runs.length+' processing runs'
  const upcoming=state.passes.filter(p=>p.start>epoch()&&!p.cancelled)
  let text=passes.map(p=>'<button class="event" data-pass="'+escapeText(p.id)+'">'+badge(passStatus(p))+' '+escapeText(p.id)+' · '+isoDay(p.start)+' '+clock(p.start).slice(0,5)+'–'+clock(p.end).slice(0,5)+(p.process?' · Est. processing '+clock(p.process).slice(0,5):'')+'</button>').join('')
  if(!text)text=state.schedule?'No scheduled passes in these 72 hours.':'Awaiting the first X-band schedule file.'
  if(runs.length)text+='<span class="hint">Select a timeline marker for details</span>'
  else if(recent)text+='<span class="hint">Last processing run · '+stamp(recent.start)+'</span>'
  if(upcoming.length)text+='<button id="upcoming" data-plans>Upcoming passes ('+upcoming.length+') →</button>'
  $('contacts').innerHTML=text
}
function drawRuns(){
  if(!state)return
  const history=historyMode()
  let rows=state.runs
  if(history){
    const query=$('find').value.trim().toLowerCase()
    rows=rows.filter(r=>(!$('result').value||$('result').value===r.status)&&(!$('scope').value||$('scope').value===r.scope)&&
      [runLabel(r),r.stage,r.id,isoDay(r.start),...Object.values(r.versions)].join(' ').toLowerCase().includes(query))
  }else if(dayMode!=='today')rows=rows.filter(r=>withinWindow(r.start))
  $('subtitle').textContent=history?rows.length+' records · UTC':dayMode==='today'?'Latest attempts across all dates · UTC':isoDay(windowStart())+' – '+isoDay(windowStart()+2*DAY)+' · UTC'
  $('listTitle').textContent=history?'Processing history':dayMode==='today'?'Recent processing':'Processing in these 72 hours'
  const limit=history?20:7
  page=Math.max(0,Math.min(page,Math.ceil(rows.length/limit)-1))
  let html='<div class="row labels"><span>Started</span><span>Pass / source</span><span>Images</span><span>Duration</span><span>Result</span></div>'
  for(const r of rows.slice(page*limit,(page+1)*limit)){
    html+='<button class="row" data-run="'+escapeText(r.id)+'"><span>'+isoDay(r.start)+'<small>'+clock(r.start)+'</small></span><span>'+escapeText(runLabel(r))+'<small>'+escapeText(r.stage)+'</small></span><span class="num"><b>'+numImages(r)+'</b>'+(r.published?'<small>LASP ↗</small>':'')+'</span><span class="duration">'+duration(r)+'</span>'+badge(r.status)+'<span class="chev">›</span></button>'
  }
  if(!rows.length)html='<p class="empty">No matching processing runs.</p>'
  if(rows.length>limit&&(history||dayMode!=='today'))html+='<div class="pages"><button data-step="-1" '+(!page?'disabled':'')+'>Previous</button>'+(page+1)+' of '+Math.ceil(rows.length/limit)+'<button data-step="1" '+((page+1)*limit>=rows.length?'disabled':'')+'>Next</button></div>'
  $('rows').innerHTML=html
}
const facts=items=>'<dl>'+items.map(([k,v])=>'<dt>'+escapeText(k)+'</dt><dd>'+escapeText(v)+'</dd>').join('')+'</dl>'
function show(title,body){
  $('content').innerHTML='<h2>'+escapeText(title)+'</h2>'+body
  if(!$('details').open)$('details').showModal()
  $('details').scrollTop=0
}
function attempt(r){
  return '<button class="attempt" data-run="'+escapeText(r.id)+'">'+isoDay(r.start)+' · '+clock(r.start)+' · '+escapeText(r.stage)+' · '+numImages(r)+' images '+badge(r.status)+'</button>'
}
function showRun(r){
  const p=passFor(r)
  let lag='Unknown'
  if(p&&r.published>=(p.received||p.end))lag=elapsed(r.published-(p.received||p.end))
  const folders=r.folders.filter(f=>/^(test\/)?20\d\d\/\d\d\/v\d+\.\d+\.\d+\/$/.test(f))
  let html=badge(r.status)+facts([['Run reference',r.id],['Started',stamp(r.start)],['Finished',stamp(r.end)],['Duration',duration(r)],['Images written',r.images],['Expected images',p?.expected??'Unknown'],['LASP transfer',r.published?stamp(r.published):'No matched receipt'],[p?.received?'Receipt to LASP':'Scheduled end to LASP',lag]])
  if(!r.passId&&runSources[r.scope])html+='<small>'+runSources[r.scope]+' No X-band pass is linked.</small>'
  for(const f of folders)html+='<p><a href="'+archive+f+'" target="_blank" rel="noopener">LASP · '+f+' ↗</a></p>'
  html+='<h3>Versions recorded for this run</h3>'+facts(Object.entries(versions).map(([key,name])=>[name,r.versions[key]||'Unreported']))
  if(p)html+='<h3>Attempts for '+escapeText(p.id)+'</h3>'+matching(p).map(attempt).join('')
  show(runLabel(r)+' · '+r.stage,html)
}
function showPass(p){
  show(p.id+' · X-band',badge(passStatus(p))+facts([['Scheduled start',stamp(p.start)],['Scheduled end',stamp(p.end)],['Received',stamp(p.received)],['Est. processing start',stamp(p.process)],['Planned levels',p.levels.join(', ')||'Unspecified'],['Expected images',p.expected??'Unknown']])+'<h3>Processing attempts</h3>'+(matching(p).map(attempt).join('')||'No processing manifest yet.'))
}
function drawGroup(group){
  if(group.length===1)return group[0].p?showPass(group[0].p):showRun(group[0].r)
  show('Timeline events · '+isoDay(group[0].t),group.map(e=>e.r?attempt(e.r):'<button class="attempt" data-pass="'+escapeText(e.p.id)+'">'+clock(e.t)+' · '+escapeText(e.p.id)+badge(e.status)+'</button>').join(''))
}
function draw(){
  const history=historyMode()
  document.querySelectorAll('nav a').forEach((a,i)=>a.classList.toggle('current',i===Number(history)))
  $('overview').hidden=$('viewer').hidden=history
  $('filters').hidden=!history
  $('all').hidden=history
  document.querySelector('.columns').classList.toggle('history',history)
  if(!state)return
  $('warnings').textContent=state.warnings.length?'Incomplete report · Check '+state.warnings.join(', '):''
  if(dayMode==='latest'&&state.runs.length)setDay(state.runs[0].start)
  drawVersions()
  drawCollectors()
  drawTimeline()
  drawRuns()
}
function stop(){
  clearInterval(playback)
  playback=null
  $('play').textContent='▶ Play'
}
function display(i){
  if(!frames.length)return
  position=(i+frames.length)%frames.length
  const f=frames[position]
  $('seek').value=position
  $('frame').src=source+'frames/'+f.image
  $('frame').alt='SunCET Level 3 · '+stamp(f.time)
  $('obs').textContent=stamp(f.time)
  $('count').textContent=(position+1)+' / '+frames.length
  $('folder').href=archive+f.path.slice(0,f.path.lastIndexOf('/')+1)
  $('jp2').href=archive+f.path
  $('type').textContent='Level 3 · SunCET'
  $('imageNote').textContent='Release '+f.version+' · One preview per available hour. Playback uses equal frame intervals.'
}
function emptyViewer(title,hint){
  stop()
  frames=[]
  $('movie').hidden=$('expand').hidden=true
  $('mediaEmpty').hidden=false
  $('mediaStatus').textContent=title
  $('mediaHint').textContent=hint
}
function loadPlayer(index){
  const next=index.frames.slice(-24).filter(f=>!f.test&&Number.isFinite(f.time)&&
    /^\d{8}_\d{6}-\d+\.\d+\.\d+\.jpg$/.test(f.image)&&
    /^20\d\d\/\d\d\/v[\d.]+\/suncet_telescope_level3_[\d_Zv.]+\.jp2$/.test(f.path))
  if(!next.length)return emptyViewer('Awaiting Level 3 flight images',
    'The latest SunCET observation will appear here once LASP publishes it. Playback covers up to 24 hourly previews.')
  $('expand').hidden=false
  const same=frames.length===next.length&&frames.at(-1)?.image===next.at(-1)?.image
  frames=next
  $('mediaEmpty').hidden=true
  $('movie').hidden=false
  $('seek').max=frames.length-1
  $('play').disabled=frames.length<2
  if(!same){stop();display(frames.length-1)}
}
async function read(name){
  const response=await fetch(source+name+'?t='+Math.floor(Date.now()/60000),{cache:'no-store',signal:AbortSignal.timeout(20000)})
  if(!response.ok)throw Error()
  return response.json()
}
async function check(){
  if(checking)return
  checking=true
  $('refresh').disabled=true
  try{
    const d=await read('status.json')
    if(d.schema!==1||!Number.isFinite(d.heartbeat)||!Array.isArray(d.runs)||!Array.isArray(d.passes))throw Error()
    if(!state||d.heartbeat>=state.heartbeat)state=d
    problem=''
  }catch{problem='Could not retrieve the Jetson report. Check the dashboard feed.'}
  health()
  draw()
  try{
    loadPlayer(await read('media.json'))
  }catch{
    emptyViewer('Preview index unavailable','Check the LASP archive for published images.')
  }finally{
    $('refresh').disabled=false
    checking=false
  }
}
function applyTheme(light){
  document.documentElement.classList.toggle('light',light)
  $('wordmark').src=light?'suncet-main.png':'suncet-white.png'
  $('theme').setAttribute('aria-pressed',String(light))
  $('theme').textContent=light?'☾':'☀'
  $('theme').title=light?'Switch to dark mode':'Switch to light mode'
}
$('theme').onclick=()=>{
  const light=!document.documentElement.classList.contains('light')
  applyTheme(light)
  try{localStorage.setItem('suncet-dashboard-theme',light?'light':'dark')}catch{}
}
try{if(localStorage.getItem('suncet-dashboard-theme')==='light')applyTheme(true)}catch{}
$('frame').onerror=()=>{stop();$('imageNote').textContent='Preview unavailable. Open the original JP2 at LASP.'}
$('play').onclick=()=>{if(playback)return stop();display(position+1);$('play').textContent='Ⅱ Pause';playback=setInterval(()=>display(position+1),750)}
$('back').onclick=()=>{stop();display(position-1)}
$('forward').onclick=()=>{stop();display(position+1)}
$('last').onclick=()=>{stop();display(frames.length-1)}
$('seek').oninput=()=>{stop();display(+$('seek').value)}
$('expand').onclick=()=>{$('expand').textContent=$('viewer').classList.toggle('large')?'Collapse ⤡':'Expand ⤢';$('viewer').scrollIntoView({block:'nearest'})}
function shift(mode,day){
  dayMode=mode
  page=0
  setDay(day)
  draw()
}
function setDay(t){
  $('day').value=isoDay(t)
  if(document.activeElement!==$('dayText'))$('dayText').value=$('day').value
}
$('dayText').onchange=()=>{
  const text=$('dayText').value.trim()
  const t=Date.parse(text+'T00:00:00Z')/1000
  if(Number.isFinite(t)&&isoDay(t)===text&&t>0)shift('manual',t)
  $('dayText').value=$('day').value
}
$('dayText').onblur=()=>{$('dayText').value=$('day').value}
$('day').onchange=()=>shift('manual',selectedDay()||epoch())
$('prev').onclick=()=>shift('manual',selectedDay()-86400)
$('next').onclick=()=>shift('manual',selectedDay()+86400)
$('today').onclick=()=>shift('today',epoch())
$('latest').onclick=()=>shift('latest',state?.runs[0]?.start||epoch())
$('refresh').onclick=check
for(const id of ['find','result','scope'])$(id).oninput=()=>{page=0;drawRuns()}
document.addEventListener('click',e=>{
  const b=e.target.closest('button')
  if(!b||!state)return
  const d=b.dataset
  if(d.station)showStation(d.station)
  if(d.plans!=null)show('Upcoming X-band passes',state.passes.filter(p=>p.start>epoch()&&!p.cancelled).map(p=>
    '<button class="attempt" data-pass="'+escapeText(p.id)+'"><b>'+escapeText(p.id)+'</b>'+stamp(p.start)+'<small>Est. processing '+stamp(p.process)+'</small></button>').join(''))
  if(d.group!=null)drawGroup(groups[d.group])
  if(d.run)showRun(state.runs.find(r=>r.id===d.run))
  if(d.pass)showPass(state.passes.find(p=>p.id===d.pass))
  if(d.step){page+=Number(d.step);drawRuns();$('log').scrollIntoView()}
})
$('details').onclick=e=>{if(e.target===$('details'))$('details').close()}
window.onhashchange=()=>{page=0;stop();draw();scrollTo(0,0)}
window.onresize=drawTimeline
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else check()})
setInterval(health,1000)
setInterval(()=>{if(dayMode==='today')setDay(epoch());if(!document.hidden)check()},60000)
setDay(epoch())
health()
draw()
check()
