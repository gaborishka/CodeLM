// Run this script in the player context in the browser test.
const check=(ok,message)=>{if(!ok)throw Error(message)}
check(document.documentElement.lang==="en-US","English document")
check($("play").getAttribute("aria-label")==="Play","English player")
check(!localVoice()||/^en([-_]|$)/i.test(localVoice().lang),"English voice")
sound=false
check(document.querySelectorAll('.ticket').length===2,'opening')
$('play').click()
check(active,'play')
$('stage').click()
check(!active,'pause')
for(let n=0;n<beats.length;n++){
 const b=beats[n]
 seek(b.start+1)
 check(current===n,'seek')
 check(target.getBoundingClientRect().width>0,'visible target')
 if(b.scene.code)check(document.querySelector('.focus mark').textContent===b.beat.target,'focus')
 check(document.documentElement.scrollWidth<=innerWidth,'overflow')
 check($('visual').getBoundingClientRect().bottom<=$('speech').getBoundingClientRect().top+1,'caption')
}
check($('pair').classList.contains('done'),'resolved')
seek(total)
toggle()
check(current===0&&active,'replay')
pause()
document.title='Passed all cues'
