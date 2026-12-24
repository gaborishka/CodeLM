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
$('play').click()
check(active,'play')
$('stage').click()
check(!active,'pause')
for(let n=0;n<beats.length;n++){
 const b=beats[n]
 seek(b.start+1)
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
 visual.querySelector('#codebox pre,.ticket,.end,.step').click()
 check(layer==='detail'&&!active&&!inside.hidden,'inside pauses')
 for(let n=0;n<scene.detail.panes.length;n++){
  turn(n);fits()
  check(inside.querySelector('.where').textContent===scene.detail.panes[n].source,'pane')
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
 turn(0);press('Fine as is');check(page===1,'next question')
 press('Not right')
 while(layer)press('Skip')
 check(where().answers.slice(0,2).join()==='fine,wrong','answers')
 check(!document.querySelector('textarea'),'no second chat')
}
document.title='Passed all cues'
