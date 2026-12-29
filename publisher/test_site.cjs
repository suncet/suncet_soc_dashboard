// Offline state and presentation checks using the same client script as Pages.
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const assert = require('node:assert/strict')
const dir = path.join(__dirname,'..',fs.existsSync(path.join(__dirname,'../docs'))?'docs':'site')
const js = fs.readFileSync(path.join(dir,'app.js'),'utf8')
const html = fs.readFileSync(path.join(dir,'index.html'),'utf8')
const elements = Object.fromEntries([...html.matchAll(/id="([\w-]+)"/g)].map(m=>[m[1], {
  classList:{toggle(){}},clientWidth:840,value:'',innerHTML:'',textContent:''
}]))
const context = vm.createContext({
  document:{documentElement:{classList:{toggle(_,on){this.on=on},contains(){return this.on}}},getElementById:id=>elements[id],addEventListener(){},querySelectorAll:()=>[],
            querySelector:()=>({classList:{toggle(){}}})},
  location:{hostname:'localhost'}, window:{}, setInterval(){},clearInterval(){}
})
vm.runInContext(js.slice(0,js.lastIndexOf('check()')),context)
const run = text=>vm.runInContext(text,context)
function testAge(age,color) {
  run('state={heartbeat:epoch() - '+age+'};health()')
  assert.equal(elements.beat.className,'beat '+color)
}
testAge(299,'ok')
testAge(600,'wait')
testAge(900,'bad')
testAge(-90,'bad')
run("problem='offline';health()")
assert.match(elements.health.textContent,/unreachable/)
run(`
problem=''
state={heartbeat:epoch(),schedule:true,versions:{},warnings:[],runs:[],passes:[
  {id:'XB-1',start:epoch()+600,end:epoch()+900,process:epoch()+1200,levels:['1','2']}]}
draw()
`)
assert.match(elements.contacts.innerHTML,/Upcoming passes/)
run("state.schedule=false;state.passes=[];draw()")
assert.match(elements.contacts.innerHTML,/Awaiting/)
run("loadPlayer({frames:[{image:'test-20261009_001432-0.1.0.jpg',path:'test/2026/10/v0.1.0/suncet_telescope_level3_20261009_001432Z_v0.1.0.jp2',test:true,version:'0.1.0',time:1791504872}]})")
assert.equal(elements.movie.hidden,true)
assert.match(elements.mediaStatus.textContent,/Awaiting Level 3 flight/)
run("loadPlayer({frames:Array(30).fill({image:'20261009_001432-1.0.0.jpg',path:'2026/10/v1.0.0/suncet_telescope_level3_20261009_001432Z_v1.0.0.jp2',version:'1.0.0',time:1791504872})})")
assert.match(elements.jp2.href,/^https:\/\/lasp\.colorado\.edu\/data\/store\/suncet\/2026\//)
assert.equal(elements.movie.hidden,false)
assert.equal(elements.count.textContent,'24 / 24')
console.log('Heartbeat, pass schedule, offline and Level 3 viewer checks passed.')
run(`
state.telemetry={
  satnogs:{source:1793634280,stored:1793634430,pull:1798502400,total:60,decoded:60,status:'Decoded',collector:'On schedule'},
  uhf:{source:1793921858,stored:1793923212,pull:1798502403,total:11,processed:7,testOnly:3,status:'Processed',collector:'Overdue'}
}
$('day').value='2027-01-01'
dayMode='manual'
state.schedule=true
state.passes=[-1,0,86400,259199,259200].map((x,i)=>({id:'XB-'+i,start:windowStart()+x,end:windowStart()+x+30}))
state.runs=[0,259199,259200].map((x,i)=>({id:'test'+i,images:1,start:windowStart()+x,status:'Succeeded',stage:'Level 1'}))
draw()
`)
assert.equal(run('windowStart()'),Date.parse('2026-12-31T00:00:00Z')/1000)
assert.deepEqual(Array.from(run('eventsForWindow().filter(e=>e.p).map(e=>e.p.id)')),['XB-1','XB-2','XB-3'])
assert.match(elements.lineCaption.textContent,/72 hours.*3 X-band passes.*2 processing runs/)
assert.match(elements.rail.innerHTML,/2026-12-31.*2027-01-01.*2027-01-02/)
assert.match(elements.rows.innerHTML,/test0/)
assert.doesNotMatch(elements.rows.innerHTML,/test2/)
assert.match(elements.collectors.innerHTML,/SatNOGS.*15:44:40.*15:47:10.*Decoded/)
assert.match(elements.collectors.innerHTML,/LASP UHF ground network.*Overdue.*Processed/)
console.log('72-hour boundaries, year rollover and collector cards passed.')

assert.match(elements.collectors.innerHTML,/2026-11-02 · 15:44:40 UTC/)
assert.match(elements.obs.textContent,/2026-10-09 · 00:14:32 UTC/)
assert.match(elements.rows.innerHTML,/2026-12-31/)
assert.ok(html.indexOf('id="versions"') > html.indexOf('id="viewer"'))
assert.match(html,/SunCET Science Operations Center Dashboard/)
assert.match(elements.versionList.innerHTML,/Pipeline software.*Metadata.*Bus version.*CSIE version.*Dual SPS version/)
assert.doesNotMatch(elements.versionList.innerHTML,/LASP|Test PSF|Data release/)
assert.match(html,/>Versions<\/h2>/)
assert.match(html,/X-band Downlink Pass Timeline/)
assert.equal(run("runLabel({scope:'Named'})"),'Custom run')
assert.equal(run("runLabel({scope:'Test'})"),'Test run')
assert.equal(run("runLabel({scope:'Named',passId:'XB-001'})"),'XB-001')
run("$('dayText').value='2028-02-29';$('dayText').onchange()")
assert.equal(elements.day.value,'2028-02-29')
run("$('dayText').value='2028-02-31';$('dayText').onchange()")
assert.equal(elements.dayText.value,'2028-02-29')
run("$('next').onclick()")
assert.equal(elements.dayText.value,'2028-03-01')
console.log('ISO dates, date navigation, header and version labels passed.')

assert.match(html,/alt="SunCET"><span>Science Operations Center Dashboard<\/span>/)
assert.ok(html.includes('https://github.com/suncet/suncet_processing_pipeline'))
assert.ok(elements.collectors.innerHTML.includes('https://dashboard.satnogs.org/d/eg1ifgcjtq77kf/suncet'))
assert.doesNotMatch(elements.collectors.innerHTML,/<button[^>]*>[^]*?<a /)
elements.theme.setAttribute=(name,value)=>{elements.theme[name]=value}
run("$('theme').onclick()")
assert.equal(elements.wordmark.src,'suncet-main.png')
assert.equal(elements.theme['aria-pressed'],'true')
run("$('theme').onclick()")
assert.equal(elements.wordmark.src,'suncet-white.png')
assert.equal(elements.theme['aria-pressed'],'false')
run("state.versions.psf='example';drawVersions()")
assert.doesNotMatch(elements.versionList.innerHTML,/PSF/)
console.log('Dark and light wordmarks, external links and PSF placement passed.')

assert.doesNotMatch(html,/Level 0[.]5 schema|Individual fixes|decoders selected|confirm which versions/i)
assert.match(html,/ground decoders associated with the flight software versions on the spacecraft bus and the two instruments/)
run(`
const example={...state.runs[0],stage:'Level 0.5',scope:'Pipeline',folders:[],
               versions:{software:'1.0.0',schema:'9.8.7',bus:'2.0.7'}}
state.versions=example.versions
state.runs=[example]
drawVersions()
$('details').open=true
showRun(example)
`)
for(const target of ['versionList','content']){
  assert.doesNotMatch(elements[target].innerHTML,/schema|9[.]8[.]7/i)
  assert.match(elements[target].innerHTML,/Pipeline software.*1[.]0[.]0.*Bus version.*2[.]0[.]7/)
}
assert.match(elements.content.innerHTML,/Level 0[.]5/)
run("location.hash='#history';$('find').value='9.8.7';drawRuns()")
assert.match(elements.rows.innerHTML,/No matching/)
run("$('find').value='2.0.7';drawRuns()")
assert.match(elements.rows.innerHTML,/test0/)
console.log('Overview, run detail and search exclude the internal database version.')

const nav=html.split('<nav>')[1].split('</nav>')[0]
assert.ok(nav.includes('href="https://lasp.colorado.edu/data/store/suncet/" target="_blank" rel="noopener">LASP Data Archive ↗'))
assert.match(nav,/<span [^>]*aria-disabled="true"[^>]*>NASA Data Archive /)
assert.doesNotMatch(nav,/<a [^>]*>NASA Data Archive/)
console.log('LASP destination and inactive NASA archive placeholder passed.')

assert.equal(elements.versionNote.textContent,'')
run("state.versions.calibration='1.2.3';drawVersions()")
assert.equal(elements.versionNote.textContent,'Calibration 1.2.3')
assert.ok(html.includes('What do these versions mean?'))

const versionGroups=elements.versionList.innerHTML.split('<div class="versionGroup">').slice(1)
assert.equal(versionGroups.length,2)
assert.match(versionGroups[0],/Pipeline software.*Metadata/)
assert.match(versionGroups[1],/Bus version.*CSIE version.*Dual SPS version/)
assert.doesNotMatch(versionGroups[0],/Bus version/)
assert.match(elements.content.innerHTML,/Pipeline software.*Metadata.*Bus version.*CSIE version.*Dual SPS version/)
console.log('Software and metadata are grouped separately from the three decoder versions.')
