'use strict'
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)]
const paths={
 tv:'M4 4h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V6q0-2 2-2M8 21h8',
 phone:'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2M11 18h2',
 settings:'M10 2h4l.6 2.3 2 .9L19 4l2 3.5-1.7 1.8.3 2.7 2.4 1-.9 4-2.5.1-1.9 2 0 2.3-4 1-1.2-2.2-2.6-.4-1.7 1.5-3-2.8 1-2.3-.9-2.2L2 13V9l2.5-.5 1.1-2.1L5 4l3.3-1.5L10 4zM15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 1 1 6.8 0',
 up:'M6 15l6-6 6 6',down:'M6 9l6 6 6-6',left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',
 power:'M12 2v10M6.4 5.4a9 9 0 1 0 11.2 0',plus:'M5 12h14M12 5v14',minus:'M5 12h14',
 pad:'M9 3h6v6h6v6h-6v6H9v-6H3V9h6z',touch:'M9 12V5a2 2 0 1 1 4 0v5l2-1 2 1 2 1 2 2-1 6-2 3h-8l-7-8q-1-3 2-2l4 3zM5 7Q4 3 7 1',
 back:'M10 6l-6 6 6 6M4 12h11q6 0 6 6',home:'M3 10l9-8 9 8v10q0 1-1 1h-5v-7H9v7H4q-1 0-1-1z',
 mute:'M3 9h4l5-5v16l-5-5H3zM16 9l6 6M16 15l6-6',info:'M12 3v18M4.2 7.5l15.6 9m0-9-15.6 9',
 play:'M5 5v14l10-7zM18 5h2v14h-2z',single:'M6 4v16l14-8z',pause:'M6 5h4v14H6zM14 5h4v14h-4z',
 rewind:'M11 5v14l-9-7zM21 5v14l-9-7z',forward:'M3 5v14l9-7zM13 5v14l9-7z',
 wifi:'M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0M8 16a6 6 0 0 1 8 0m-4 3v.5',
 keyboard:'M2 5h20v14H2zM6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8',
 source:'M8 7V4h13v16H8v-3M2 12h13m-4-4 4 4-4 4',
 moon:'M21 15a9.5 9.5 0 0 1-12-12 9.5 9.5 0 1 0 12 12zM17 2v6M14 5h6',
 more:'M4 12h.2m7.8 0h.2m7.8 0h.2',close:'M6 6l12 12M6 18 18 6',
 star:'M12 2l3 6.4 7 1-5 5 1 7-6-3.4-6 3.4 1-7-5-5 7-1z',
 ble:'M5 6l14 12-7 5V1l7 5L5 18',
 xbox:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M5 19Q10 8 18 4M19 19Q14 8 6 4',
 add:'M5 12h14M12 5v14'
}
const icon=i=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path '+(i==='more'?'style="stroke-width:4"':'')+' d="'+paths[i]+'"/></svg>'
all('[data-i]').forEach(el=>el.outerHTML=icon(el.dataset.i))
const sheet=$('#sheet'),content=$('#content'),toast=$('#toast')
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
let token=location.hash.slice(1)||sessionStorage.remoteKey||''
if(token){sessionStorage.remoteKey=token;history.replaceState(null,'','/')}
let hub={},tv={},state={},timeout,seq=0,checking=false,ending=false
const msg=(s,delay=3600)=>{
 clearTimeout(timeout);(sheet.open?sheet:document.body).append(toast)
 toast.textContent=s;toast.hidden=false;timeout=setTimeout(()=>toast.hidden=true,delay)
}
async function api(op,params={}){
 const res=await fetch('/api/'+op,{method:'POST',headers:{'Content-Type':'application/json','X-Remote':token},body:JSON.stringify({id:tv.id,...params})})
 if(res.status===403)throw Error('Access expired. Reopen Remote Pro or scan the current QR code.')
 const data=await res.json()
 if(!res.ok)throw Error(data.error)
 return data
}
function fail(e){msg(e.message||'Connection lost',5500)}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();fail(e.reason)})
function show(title,html){
 ++seq;toast.hidden=true;$('#heading').textContent=title;content.innerHTML=html
 if(!sheet.open)sheet.showModal()
 sheet.scrollTop=0
 return seq
}
function closeSheet(){++seq;toast.hidden=true;sheet.close()}
$('#close').onclick=closeSheet
sheet.addEventListener('cancel',()=>{++seq;toast.hidden=true})
sheet.onclick=e=>{if(e.target===sheet){const r=sheet.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeSheet()}}
const bind=(id,fn)=>{if($(id))$(id).onclick=fn}
function paint(){
 const live=!!state.online
 $('#status').innerHTML=icon(tv.kind==='ble'?'ble':'wifi')+'<span>'+(!tv.id?'Setup':state.online===undefined?'Checking':live?'Connected':'Offline')+'</span>'
 $('#status').classList.toggle('live',live)
 $('#title').textContent=state.title||(tv.id?'Connecting…':'Add your TV')
 let detail=state.detail||(tv.id?hub.types[tv.kind]:'Choose a Wi-Fi or Bluetooth connection.')
 const m=state.media,bar=$('#progress')
 bar.hidden=!(m?.duration&&m.position!=null)
 if(!bar.hidden){
  bar.max=m.duration;bar.value=m.position
  const clock=x=>Math.floor(x/60000)+':'+String(Math.floor(x/1000)%60).padStart(2,'0')
  detail+='  ·  '+clock(m.position)+' / '+clock(m.duration)
 }
 $('#detail').textContent=detail
 $('#timer span').textContent=state.seconds?Math.ceil(state.seconds/60)+' min':'Sleep'
 $('#now').textContent=tv.kind==='ble'?'BLUETOOTH':'ON SCREEN'
}
async function refresh(){
 if(ending||checking)return
 const id=tv.id
 checking=true
 try{
  if(!id){await api('list');return}
  const next=await api('state')
  if(id!==tv.id)return
  if(next.notice&&next.notice!==state.notice)msg(next.notice)
  state=next;paint()
 }catch(e){
  if(id!==tv.id)return
  state={online:false,title:'Connection lost',detail:e.message};paint()
 }finally{checking=false}
}
async function load(id){
 hub=await api('list')
 const next=hub.devices.find(x=>x.id===(id||hub.selected))||hub.devices[0]||{}
 if(next.id!==tv.id)state={}
 tv=next
 $('#deviceName').textContent=tv.name||'Add TV'
 $('#phone').hidden=!hub.local
 const split=['samsung','lg'].includes(tv.kind)
 $('[data-key=pause]').hidden=!split
 $('[data-key=play]').innerHTML=icon(split?'single':'play')
 $('[data-key=play]').title=split?'Play':'Play or pause'
 $('[data-key=play]').setAttribute('aria-label',split?'Play':'Play or pause')
 $('#infoLabel').textContent=tv.kind==='roku'?'Options':'Info'
 $('#source').disabled=tv.kind==='ble'
 $('#timer').disabled=['ble','samsung'].includes(tv.kind)
 $('#apps').hidden=tv.kind==='ble'
 paint();tiles();refresh()
}
function tiles(){
 const el=$('#tiles')
 if(tv.kind==='ble'){
  el.innerHTML='<p style="grid-column:1/-1">Pair <b>'+esc(hub.computer||'the PC')+'</b> from the TV’s Bluetooth keyboard menu. Tap OK to select. Media key support varies by TV.</p><button style="grid-column:1/-1" id="bleManage">Bluetooth settings</button>'
  bind('#bleManage',devices);return
 }
 el.innerHTML=''
 for(const a of tv.favorites||[]){
  const b=document.createElement('button')
  b.className='tile';b.title=a.name;b.setAttribute('aria-label',a.name)
  const label=a.name.toLowerCase()
  if(label.startsWith('netflix')){b.classList.add('netflix');b.innerHTML='<b>NETFLIX</b>'}
  else if(label.startsWith('hulu')){b.classList.add('hulu');b.innerHTML='<b>hulu</b>'}
  else if(label.startsWith('paramount')){b.classList.add('paramount');b.innerHTML='<b>Paramount+</b>'}
  else if(label.startsWith('xbox')){
   b.classList.add('xbox');b.innerHTML='<b>'+icon('xbox')+esc(a.name.split(' (')[0])+'</b><small>'+esc(a.name.match(/HDMI ?\d/i)?.[0]||'')+'</small>'
  }else b.textContent=a.name
  b.onclick=()=>launch(a);el.append(b)
 }
 if(!tv.favorites?.length||tv.favorites.length%2){
  const b=document.createElement('button');b.className='tile';b.innerHTML=icon('add')+(tv.id?'Add favorite':'Add TV')
  if(!tv.favorites?.length)b.style.gridColumn='1/-1'
  b.onclick=()=>tv.id?apps():devices();el.append(b)
 }
}
async function launch(a){await api('launch',{app:a.id});closeSheet();msg('Opening '+a.name);setTimeout(refresh,1100)}
const button=(id,label,cls='')=>'<button id="'+id+'" class="'+cls+'">'+label+'</button>'
const label=(d)=>esc(d.name)+'<small>'+esc(hub.types[d.kind])+(d.ip?' · '+esc(d.ip):'')+'</small>'
async function devices(){
 await load(tv.id)
 show('Your TVs',hub.devices.map((d,i)=>'<div class="listrow">'+button('tv'+i,label(d),d.id===tv.id?'selected':'')+(hub.local?'<button id="manage'+i+'" aria-label="Manage '+esc(d.name)+'">'+icon('more')+'</button>':'')+'</div>').join('')+
 (hub.local?'<hr>'+button('add',icon('wifi')+'Add Wi-Fi TV','primary')+button('bt',icon('ble')+'Bluetooth keyboard'):'<p>Use the PC to add or pair TVs.</p>'))
 hub.devices.forEach((d,i)=>{
  bind('#tv'+i,async()=>{
   await api('select',{id:d.id});closeSheet();await load(d.id)
   if(hub.local&&d.kind!=='roku'&&d.kind!=='ble')await pairing('connect',{id:d.id})
   if(hub.local&&d.kind==='ble')bluetooth()
  })
  bind('#manage'+i,()=>manage(d))
 })
 bind('#add',add);bind('#bt',bluetooth)
}
function manage(d){
 const ble=d.kind==='ble'
 show('Manage TV','<form><label>Name<input id="name" maxlength="52" required value="'+esc(d.name)+'"></label>'+
 (!ble?'<label>TV address<input id="ip" required value="'+esc(d.ip)+'"></label><label>Wake MAC address (optional)<input id="mac" value="'+esc(d.mac)+'" placeholder="00:11:22:33:44:55"></label>':'')+
 button('save','Save changes','primary')+'</form>'+button('pair',ble?'Bluetooth settings':d.kind==='roku'?'Check connection':'Pair again')+button('remove','Remove TV','danger'))
 $('form').onsubmit=async e=>{
  e.preventDefault();await api('edit',{id:d.id,name:$('#name').value,ip:$('#ip')?.value||'',mac:$('#mac')?.value||''});await devices()
 }
 bind('#pair',()=>ble?bluetooth():pairing('pair',{id:d.id}))
 bind('#remove',async()=>{
  if(!confirm('Remove '+d.name+' and its saved favorites?'))return
  await api('remove',{id:d.id});await devices()
 })
}
function add(){
 show('Add a Wi-Fi TV','<p>Turn on the TV and connect it to the same network as this PC.</p>'+button('find',icon('wifi')+'Find TVs nearby')+'<div id="found" class="stack"></div><form><label>TV system<select id="kind">'+Object.entries(hub.types).filter(([k])=>k!=='ble').map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select></label><p id="help"></p><label>TV address<input required id="ip" inputmode="decimal" placeholder="192.168.1.20"></label><label>Nickname (optional)<input id="name" maxlength="52" placeholder="Living room"></label>'+button('pair','Connect','primary')+'</form>')
 const help=()=>$('#help').textContent=({roku:'Enable Control by mobile apps in Roku network settings.',android:'Use a TV with Android TV Remote Service. Enter the code shown on the TV when asked.',lg:'Enable LG Connect Apps or TV On With Mobile and allow pairing on the TV.',samsung:'Allow the Remote Pro request on the TV. Modern Tizen models only.'})[$('#kind').value]
 $('#kind').onchange=help;help()
 $('form').onsubmit=e=>{e.preventDefault();pairing('add',{kind:$('#kind').value,ip:$('#ip').value,name:$('#name').value})}
 bind('#find',async e=>{
  const btn=e.currentTarget,box=$('#found');btn.disabled=true;box.innerHTML='<p>Looking for TVs…</p>'
  try{
   const {results}=await api('discover')
   box.innerHTML=results.length?'':'<p>No TVs found. You can enter the address from the TV’s network settings below.</p>'
   for(const d of results){
    const b=document.createElement('button');b.textContent=(d.name||hub.types[d.kind])+' · '+d.ip
    b.onclick=()=>{$('#ip').value=d.ip;$('#kind').value=d.kind;$('#name').value=d.name;help();$('#pair').focus()};box.append(b)
   }
  }catch(e){box.textContent=e.message}finally{btn.disabled=false}
 })
}
async function pairing(op,params){
 const rev=show('Connecting…','<p>Allow Remote Pro on the TV if prompted. Pairing can take up to 40 seconds.</p>')
 try{
  const r=await api(op,params)
  if(rev!==seq)return
  if(r.pin){
   show('Pair Android TV','<form><label>Code shown on your TV<input id="code" maxlength="6" pattern="[0-9a-fA-F]{6}" autocomplete="off" required></label>'+button('finish','Pair','primary')+'</form>')
   $('form').onsubmit=e=>{e.preventDefault();pairing('pair',{id:r.pin,code:$('#code').value})};$('#code').focus();return
  }
  closeSheet();await load(r.selected)
  if(r.computer)bluetooth();else msg('Connected to '+tv.name)
 }catch(e){
  if(rev!==seq)return
  show('Could not connect','<p class="error">'+esc(e.message)+'</p>'+button('retry','Try again','primary')+button('return','Your TVs'))
  bind('#retry',()=>pairing(op,{...params,code:''}));bind('#return',devices)
 }
}
async function bluetooth(){
 const d=hub.devices.find(t=>t.kind==='ble')
 const active=d&&(await api('state',{id:d.id})).advertising
 show('Bluetooth keyboard','<p>Experimental · Works only with TVs that accept Bluetooth LE keyboards. Audio-only Bluetooth won’t work.</p><p>Start the keyboard here, then open Bluetooth accessories on your TV. Look for <b>'+esc(hub.computer)+'</b> and approve the pairing on both devices if asked.</p><p>Connect just one TV. Other nearby devices may see this PC while it advertises. Avoid typing passwords.</p>'+
 (active?button('use','Use keyboard','primary')+button('stop','Stop Bluetooth','danger'):button('start','Start keyboard','primary')))
 bind('#start',()=>pairing('add',{kind:'ble',name:'Bluetooth TV'}))
 bind('#use',async()=>{await api('select',{id:d.id});closeSheet();await load(d.id)})
 bind('#stop',async()=>{await api('stop',{id:d.id});closeSheet();await load(tv.id);msg('Keyboard stopped')})
}

async function apps(inputs=false){
 if(!tv.id)return devices()
 if(tv.kind==='ble')return msg('App launch requires Wi-Fi.')
 if(inputs&&!['roku','lg'].includes(tv.kind))return send('source')
 const rev=show(inputs?'TV inputs':'Apps & inputs','<input id="filter" type="search" aria-label="Filter apps" placeholder="Filter by name"><div class="stack" id="results"><p>Getting apps…</p></div>')
 const box=$('#results'),filter=$('#filter')
 let list=[],error=''
 try{list=(await api('apps')).apps}catch(e){error=e.message}
 if(rev!==seq)return
 if(!inputs)for(const a of tv.favorites)if(!list.some(x=>x.id===a.id))list.unshift(a)
 if(tv.kind==='android')filter.insertAdjacentHTML('beforebegin','<p>Suggested apps open if installed on this TV.</p>')
 function draw(){
  box.innerHTML=error?'<p>'+esc(error)+'</p>':''
  const visible=list.filter(a=>(!inputs||a.type==='tvin'||/^(input:|tvinput\.)/.test(a.id))&&a.name.toLowerCase().includes(filter.value.toLowerCase()))
  if(!visible.length&&!error)box.innerHTML='<p>No matches. Some TVs don’t report their app list.</p>'
  visible.forEach(a=>{
   const row=document.createElement('div');row.className='listrow'
   const b=document.createElement('button');b.textContent=a.name;b.onclick=()=>launch(a)
   const star=document.createElement('button'),pinned=tv.favorites.some(x=>x.id===a.id)
   star.innerHTML=icon('star');star.classList.toggle('selected',pinned)
   star.setAttribute('aria-label',(pinned?'Unpin ':'Pin ')+a.name)
   star.setAttribute('aria-pressed',pinned)
   star.onclick=async()=>{
    const result=await api('pin',{app:a.id,name:a.name})
    tv.favorites=result.favorites;tiles();draw()
   }
   row.append(b,star);box.append(row)
  })
 }
 filter.oninput=draw;draw()
}
function keyboard(){
 if(!tv.id)return devices()
 show('TV keyboard','<p>Open a text field on your TV first. Avoid passwords on a shared connection.</p><form><input id="words" aria-label="Text for TV" autocomplete="off" maxlength="180" placeholder="Type here…" required>'+button('send','Send text','primary')+'</form><div class="grid">'+button('erase','Backspace')+button('enter','OK')+'</div>'+(tv.kind==='roku'?button('search','Search Roku'):''))
 const input=$('#words');input.focus()
 $('form').onsubmit=async e=>{
  e.preventDefault();$('#send').disabled=true
  try{await api('type',{text:input.value});input.value='';msg('Text sent');input.focus()}finally{if($('#send'))$('#send').disabled=false}
 }
 bind('#erase',()=>send('backspace'));bind('#enter',()=>send('ok'))
 bind('#search',async()=>{await api('search',{text:input.value});closeSheet()})
}
function sleep(){
 if(!tv.id)return devices()
 show('Sleep timer','<p>'+esc(tv.name)+' · '+(state.seconds?Math.ceil(state.seconds/60)+' minutes left.':'No timer running.')+' Keep this PC awake until the timer ends.</p><div class="grid">'+[15,30,45,60,90,120].map(m=>button('m'+m,m+' min')).join('')+'</div>'+button('m0','Cancel timer'))
 for(const minutes of [0,15,30,45,60,90,120])bind('#m'+minutes,async()=>{
  await api('timer',{minutes});closeSheet();refresh();msg(minutes?'Timer set for '+minutes+' minutes':'Timer canceled')
 })
}
function more(){
 if(!tv.id)return devices()
 show('More controls',(tv.kind==='roku'?button('replay','Instant replay')+button('beep','Find physical remote'):tv.kind!=='ble'?button('menu','TV menu'):'')+
 (tv.mac?button('wake','Wake TV'):'')+button('switch','Switch TV')+button('options','Settings'))
 bind('#replay',()=>send('replay'));bind('#beep',()=>send('findremote'));bind('#menu',()=>send('menu'))
 bind('#wake',async()=>msg((await api('wake')).message));bind('#switch',devices);bind('#options',settings)
}
async function phone(){
 if(!hub.sharing){
  show('Use your phone','<p>Share the remote on a trusted home network. Anyone with the QR link can use your saved TVs. The connection uses local HTTP.</p><p>Keep this PC awake. Closing all remote windows ends sharing after about 95 seconds unless a timer is running.</p>'+button('enable','Enable phone access','primary'))
  bind('#enable',()=>share(true));return
 }
 await share(true)
}
async function share(enable){
 const result=await api('share',{enable});hub.sharing=enable
 if(!enable){closeSheet();msg('Phone access stopped');return}
 show('Phone access is on','<p>Scan this code on the same Wi-Fi and keep the link private.</p><img id="qr" alt="Private connection QR code" src="data:image/svg+xml;base64,'+result.qr+'">'+button('copy','Copy private link')+button('disable','Stop phone access','danger'))
 bind('#copy',async()=>{await navigator.clipboard.writeText(result.url);msg('Link copied')})
 bind('#disable',()=>share(false))
}
function settings(){
 show('Settings',button('choose','Your TVs')+(hub.local?button('share','Phone remote'+(hub.sharing?' · On':''))+button('bluetooth','Bluetooth keyboard'):'')+
 '<hr><h2>Keyboard shortcuts</h2><p>Arrows to move · Enter to select · Esc to go back · H for Home · Space for playback · M to mute · + / − for volume · K to type · I for options · 1–9 for favorites.</p><p>Hold directions, volume or channel buttons to repeat. Switch to the swipe pad to navigate by touch.</p>'+
 (hub.local?button('exit','Quit Remote Pro','danger'):''))
 bind('#choose',devices);bind('#share',phone);bind('#bluetooth',bluetooth)
 bind('#exit',async()=>{
  if(!confirm('Quit Remote Pro? This stops all timers, Bluetooth and phone access.'))return
  ending=true;await api('exit');window.close();document.body.textContent='Remote Pro has stopped. You can close this window.'
 })
}
let waiting=0,queue=Promise.resolve()
function send(key){
 if(!tv.id)return devices()
 if(waiting>=3)return
 const id=tv.id;waiting++
 const b=$('[data-key="'+key+'"]')
 if(b){b.classList.add('pressed');setTimeout(()=>b.classList.remove('pressed'),130)}
 queue=queue.then(async()=>{
  if(id!==tv.id)return
  const res=await api('key',{key,id})
  if(res.message)msg(res.message)
  if(['power','home','play','pause'].includes(key))setTimeout(refresh,750)
 }).catch(fail).finally(()=>waiting--)
 return queue
}
let hold,repeat
function release(){clearTimeout(hold);clearInterval(repeat)}
window.addEventListener('blur',release)
for(const b of all('[data-key]')){
 const key=b.dataset.key
 if(['volup','voldown','chup','chdown','up','down','left','right'].includes(key)){
  b.onpointerdown=e=>{
   if(e.button!==0||!e.isPrimary)return
   b.setPointerCapture(e.pointerId);release();send(key)
   hold=setTimeout(()=>repeat=setInterval(()=>{if(!waiting)send(key)},145),300)
  }
  b.onlostpointercapture=b.onpointercancel=b.onpointerup=release
  b.oncontextmenu=e=>e.preventDefault()
  b.onclick=e=>{if(e.detail===0)send(key)}
 }else b.onclick=()=>send(key)
}
function mode(swipe){
 $('#pad').hidden=swipe;$('#touch').hidden=!swipe
 $('#padBtn').setAttribute('aria-pressed',!swipe);$('#touchBtn').setAttribute('aria-pressed',swipe)
}
bind('#padBtn',()=>mode(false));bind('#touchBtn',()=>mode(true))
const touch=$('#touch')
let start
touch.onpointerdown=e=>{start=[e.clientX,e.clientY];touch.setPointerCapture(e.pointerId)}
touch.onpointerup=e=>{
 if(!start)return
 const x=e.clientX-start[0],y=e.clientY-start[1];start=null
 send(Math.hypot(x,y)<17?'ok':Math.abs(x)>Math.abs(y)?x>0?'right':'left':y>0?'down':'up')
}
touch.onclick=e=>{if(!e.detail)send('ok')}
bind('#devices',devices);bind('#phone',phone);bind('#settings',settings);bind('#more',more)
bind('#apps',()=>apps());bind('#keyboard',keyboard);bind('#source',()=>apps(true));bind('#timer',sleep)
let tabbing=false
window.addEventListener('pointerdown',()=>tabbing=false)
window.addEventListener('keydown',e=>{
 if(e.key==='Tab')tabbing=true
 if(sheet.open||e.altKey||e.ctrlKey||e.metaKey||!tv.id)return
 if((e.key==='Enter'||e.key===' ')&&e.target.matches('button:focus-visible')&&tabbing)return
 const key=({ArrowUp:'up',ArrowDown:'down',ArrowLeft:'left',ArrowRight:'right',Enter:'ok',Escape:'back',Backspace:'back',' ':'play','+':'volup','=':'volup','-':'voldown',',':'rewind','.':'forward'})[e.key]||({m:'mute',h:'home',i:'info',k:'keyboard','/':'keyboard',r:tv.kind==='roku'?'replay':null})[e.key.toLowerCase()]
 if(key){
  e.preventDefault()
  if(e.repeat&&(!['up','down','left','right','volup','voldown'].includes(key)||waiting))return
  if(key==='keyboard')keyboard();else send(key)
 }else if(!e.repeat&&/^[1-9]$/.test(e.key)&&tv.favorites[e.key-1])launch(tv.favorites[e.key-1])
})
async function init(){
 await load()
 if(!tv.id)await devices()
 else if(hub.local&&!['roku','ble'].includes(tv.kind)){
  try{await api('connect');await refresh()}catch(e){fail(e)}
 }
}
init().catch(fail)
setInterval(refresh,5000)
document.addEventListener('visibilitychange',()=>{release();if(!document.hidden)refresh()})

