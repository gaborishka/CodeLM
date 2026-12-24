// Run this script in the player context in the browser test.
const check=(ok,message)=>{if(!ok)throw Error(message)}
check(document.documentElement.lang==="en-US","English document")
check($("play").getAttribute("aria-label")==="Play","English player")
check(!localVoice()||/^en([-_]|$)/i.test(localVoice().lang),"English voice")
if(data.scenes[0].tickets)check(document.querySelectorAll('.ticket').length===2,'opening')
const startPace=pace
for(const _ of paces){
 const before=pace
 $('pace').click()
 check(pace!==before&&$('pace').textContent===pace+'×'&&(!player||player.playbackRate===pace),'pace')
}
check(pace===startPace,'pace cycles')
check($('sound').getBoundingClientRect().right<=innerWidth&&$('track').getBoundingClientRect().width>80,'controls fit')
check($('cover').textContent.includes(data.title)&&$('cover').scrollHeight<=innerHeight&&$('cover').scrollWidth<=innerWidth,'the cover says what this is')
$('cover').click()
check(active&&!$('cover'),'play')
$('stage').click()
check(!active,'pause')
for(let n=0;n<beats.length;n++){
 const b=beats[n]
 seek(b.start+Math.min(1.5,b.duration-.05))
 check(current===n,'seek')
 check(target.getBoundingClientRect().width>0,'visible target')
 check($('chips').getBoundingClientRect().bottom<=document.querySelector('nav').getBoundingClientRect().top+1,'chips')
 check($('speech').getBoundingClientRect().bottom<=$('chips').getBoundingClientRect().top+1,'chips below caption')
 if(b.scene.code)check(document.querySelector('.focus mark').textContent===b.beat.target,'focus')
 check(document.documentElement.scrollWidth<=innerWidth,'overflow')
 check($('visual').getBoundingClientRect().bottom<=$('speech').getBoundingClientRect().top+1,'caption')
}
if(data.scenes.at(-1).tickets)check($('pair').classList.contains('done'),'resolved')
for(const scene of data.scenes){
 const own=beats.filter(b=>b.scene===scene),end=own.at(-1)
 if(scene.link){
  seek(end.start+1);check($('link').classList.contains('settled'),'link result')
  const box=$('visual').getBoundingClientRect(),r=$('link').getBoundingClientRect()
  check(r.top>=box.top-1&&r.bottom<=box.bottom+1,'link fits')
  const note=document.querySelector('.wire span').getBoundingClientRect()
  for(const card of document.querySelectorAll('.end')){const c=card.getBoundingClientRect();check(note.right<=c.left+1||note.left>=c.right-1,'link note clear')}
  seek(own[0].start+1);check(!$('link').classList.contains('settled')&&!$('link').classList.contains('swapped'),'link rewinds')
 }
 if(scene.funnel){
  const lit=()=>document.querySelectorAll('#dots i:not(.out)').length
  for(const b of own){seek(b.start+1);check(lit()===scene.funnel[b.beat.target-1].count,'funnel count')}
  const box=$('visual').getBoundingClientRect(),r=$('funnel').getBoundingClientRect()
  check(r.top>=box.top-1&&r.bottom<=box.bottom+1,'funnel fits')
  seek(own[0].start+1);check(lit()===scene.funnel[0].count,'funnel rewinds')
 }
}
seek(total)
toggle()
check(current===0&&active,'replay')
pause()
// The cursor finds its place even when the camera was still inside the previous scene.
if(proof(beats[0])||proof(beats[1])){
 const inner=beats.findIndex(proof)
 beats.forEach((b,n)=>{
  if(n===inner)return
  seek(b.start+1);const right=[...to,...rest].map(Math.round).join()
  seek(beats[inner].start+1);openDetail();seek(b.start+1)
  check([...to,...rest].map(Math.round).join()===right,'cursor after looking inside '+(n+1))
  check(rest[0]>=0&&rest[0]<=innerWidth&&rest[1]>=0&&rest[1]<=innerHeight,'cursor on screen')
 })
}
// Clicking a scene moves the camera inside it, and leaving resumes playback.
const fits=()=>{
 const s=$('stage').getBoundingClientRect(),b=inside.firstElementChild
 check(inside.scrollWidth<=inside.clientWidth+1,'inside width '+page)
 check(document.documentElement.scrollWidth<=innerWidth,'inside overflow')
 check(b.offsetTop>=0&&inside.scrollHeight<=Math.max(inside.clientHeight,b.offsetHeight)+1,'inside reachable')
 check(s.width>0,'stage')
}
for(const scene of data.scenes.filter(s=>s.detail)){
 const own=beats.filter(b=>b.scene===scene)
 seek(own.at(-1).start+1);toggle()
 visual.querySelector('#codebox pre,.ticket,.zone,.end,.step,#recap li').click()
 check(layer==='detail'&&!active&&!inside.hidden,'inside pauses')
 for(let n=0;n<scene.detail.panes.length;n++){
  turn(n);fits()
  check(inside.querySelector('.where').firstChild.textContent===scene.detail.panes[n].source,'pane')
  check(inside.querySelectorAll('mark').length===(scene.detail.panes[n].target?1:0),'highlight')
 }
 [...inside.querySelectorAll('button')].at(-1).click()
 check(!layer&&active&&!resume,'resume after inside')
 pause()
 for(const pane of scene.detail.panes.filter(p=>p.from)){
  openDetail(undefined,[pane.from])
  check(scene.detail.panes[page].from===pane.from,'click opens the matching pane')
  document.onkeydown({key:'Escape',code:'Escape',target:document.body,preventDefault(){}})
  check(!layer&&!active,'escape keeps the pause')
 }
}
// A flow keeps every row inside the sheet, opens the stage on screen and looks the same in both directions.
for(const scene of data.scenes.filter(s=>s.flow)){
 const own=beats.filter(b=>b.scene===scene)
 const paint=()=>[...$('sheet').children].map(e=>[e.className,e.textContent,e.style.transform,e.style.opacity,e.style.visibility].join('|')).join('\n')+$('side').textContent+$('sheet').style.getPropertyValue('--paper')
 const moments=own.flatMap(b=>[.1,.3,.5,.9,2].map(t=>b.start+t)),seen=moments.map(t=>{seek(t);return paint()})
 for(let k=moments.length-1;k>=0;k--){seek(moments[k]);check(paint()===seen[k],'flow rewinds '+k)}
 own.forEach((b,k)=>{
  seek(b.start+3)
  const box=$('sheet').getBoundingClientRect()
  for(const line of sheet.lines.filter(l=>!['out','gone','fold'].includes(l.how))){
   const r=line.el.getBoundingClientRect()
   check(r.left>=box.left-1&&r.right<=box.right+1&&r.top>=box.top-1&&r.bottom<=box.bottom+1,'row fits in stage '+(k+1))
  }
  check(parseFloat(getComputedStyle($('sheet')).fontSize)>=11.5,'readable stage '+(k+1))
  check($('sheet').classList.contains('read')===!scene.flow[k].run&&$('side').textContent.includes(scene.flow[k].run?'Captured from a run':'not run'),'evidence label')
  $('sheet').click()
  check(layer==='detail'&&inside.querySelector('.where').firstChild.textContent===scene.flow[k].source,'stage opens its own code')
  for(let n=0;n<b.beat.detail.panes.length;n++){turn(n);fits()}
  check(where().stage===scene.flow[k].name,'agent sees the stage')
  while(layer)back()
 })
 $('rail').children[1].click();check(current===beats.indexOf(own[1])&&!active,'station')
 check($('rail').children[1].getAttribute('aria-current')==='step','current stage is announced')
}
// A board keeps everything on its paper, shows the last step of each sentence and looks the same in both directions.
for(const scene of data.scenes.filter(s=>s.board)){
 const own=beats.filter(b=>b.scene===scene)
 const paint=()=>[...$('board').querySelectorAll('*')].filter(e=>getComputedStyle(e).visibility!=='hidden').map(e=>(e.getAttribute('style')||'').split('; ').map(x=>x.replace(/;$/,'')).sort().join()+'|'+(e.getAttribute('d')||'')).join('\n')+$('board').textContent
 const moments=own.flatMap(b=>[0,.3,.7,1.1,1.6,2.1].filter(t=>t<b.duration).map(t=>b.start+t)),seen=moments.map(t=>{seek(t);return paint()})
 for(let k=moments.length-1;k>=0;k--){seek(moments[k]);check(paint()===seen[k],'board rewinds '+k)}
 own.forEach((b,k)=>{
  seek(b.start+b.duration-.01)
  const paper=$('board').getBoundingClientRect(),frame=scene.board.frames[b.beat.last]
  const within=(r,name)=>check(r.left>=paper.left-2&&r.right<=paper.right+2&&r.top>=paper.top-2&&r.bottom<=paper.bottom+2,name+' fits in '+scene.title+' '+(k+1))
  const lit=[...document.querySelectorAll('.it')].filter(x=>x.style.visibility!=='hidden').map(x=>x.dataset.id)
  check(lit.sort().join()===frame.items.map(x=>x.id).sort().join(),'items of '+scene.title+' '+(k+1)+': '+lit)
  document.querySelectorAll('.zone').forEach(x=>within(x.getBoundingClientRect(),x.dataset.id))
  for(const x of document.querySelectorAll('.it')){
   if(x.style.visibility==='hidden')continue
   within(x.getBoundingClientRect(),x.dataset.id)
   for(const skin of x.querySelectorAll('.skin'))if(skin.style.opacity!=='0')check(skin.scrollWidth<=x.clientWidth+2,'words of '+x.dataset.id+' fit in '+scene.title)
  }
  check(parseFloat(getComputedStyle($('board')).fontSize)>=8,'readable '+scene.title)
  check($('proof').textContent.slice(2)===frame.proof&&frame.proof,'the origin is named')
  check(!board.balls.some(x=>x.node.style.opacity>0),'messages have arrived')
 })
 own.forEach((b,k)=>{
  seek(b.start+b.duration-.01)
  // A click on a card opens the lines it shows now, and things of one group never lie on each other.
  for(const x of scene.board.frames[b.beat.last].items.filter(x=>x.card!==undefined)){
   document.querySelector('.it[data-id="'+x.id+'"]').click()
   check(shown().panes[page].from===x.id&&(b.beat.detail||shown().panes[page].source===scene.board.cards[x.card].source),'a code card opens its code '+scene.title+' '+(k+1))
   while(layer)back()
  }
  const all=[...document.querySelectorAll('.it')].filter(x=>x.style.visibility!=='hidden'&&!x.querySelector('path')).map(x=>[x.dataset.id,x.getBoundingClientRect()])
  for(const [n,p] of all)for(const [m,q] of all)check(n>=m||p.right<=q.left+1||q.right<=p.left+1||p.bottom<=q.top+1||q.bottom<=p.top+1,n+' and '+m+' stay apart in '+scene.title)
 })
}
for(const scene of data.scenes.filter(s=>s.recap)){
 seek(beats.find(b=>b.scene===scene).start+1)
 check(document.querySelectorAll('#recap li').length===scene.recap.length,'recap')
 const box=visual.getBoundingClientRect(),r=$('recap').getBoundingClientRect()
 check(r.top>=box.top-1&&r.bottom<=box.bottom+1,'recap fits')
 for(const row of $('recap').children){
  const wide=node=>{const range=document.createRange();range.selectNodeContents(node);return range.getBoundingClientRect()}
  check(wide(row.children[1]).right<=wide(row.children[2]).left,'recap names clear')
 }
 $('recap').children[2].click()
 check(shown().panes[page].label===scene.recap[2].name,'recap opens the stage')
 while(layer)back()
}
check($('spent').textContent===(data.usage?'made with '+short(data.usage.written+data.usage.read)+' tokens':'tokens not measured'),'token count')
check($('spent').getBoundingClientRect().right<=innerWidth&&$('spent').getBoundingClientRect().width>20,'token count on screen')
$('spent').click();check(layer==='cost'&&/token/i.test(inside.textContent),'cost');fits();while(layer)back()
if(data.scenes.at(-1).resolved){seek(total-.01);check([...document.querySelectorAll('.slash')].map(x=>getComputedStyle(x).opacity).join()==='0,1','only the duplicate is crossed out')}
if(!$('scope').hidden){$('scope').click();check(layer==='scope','scope');fits();while(layer)back()}
// Seeking or pressing Play while inside returns to the scene.
openDetail();seek(0);check(!layer&&current===0,'seek leaves')
// The agent moves the page and shows extra proof without a rebuild.
const lastScene=data.scenes.length
obey({do:'show',scene:lastScene,beat:1})
check(where().scene===lastScene&&!active,'agent moves the page')
obey({do:'reveal',detail:{why:'Because.',panes:[{label:'Extra',source:'x.ts · 1',code:'let y = 1',target:'y'}]}})
check(where().looking_at.label==='Extra','agent shows proof');fits()
back();check(!layer&&!extra&&!active,'proof closes')
// The ending asks for a verdict on every open point, one at a time. Words stay in the chat.
if(data.checks.length>1){
 finish()
 check(layer==='checks'&&page===0,'checks at the end')
 const press=label=>[...inside.querySelectorAll('button')].find(b=>b.textContent===label).click()
 for(let n=0;n<data.checks.length;n++){turn(n);fits();check(inside.querySelector('h2').textContent===data.checks[n].ask,'question')}
 const [fine,wrong]=verdicts
 turn(0);press(fine[0]);check(page===1,'next question')
 press(wrong[0])
 while(layer)press('Not sure')
 check(where().answers.slice(0,2).join()===fine[1]+','+wrong[1],'answers')
 check(!document.querySelector('textarea'),'no second chat')
}
document.title='Passed all cues'
