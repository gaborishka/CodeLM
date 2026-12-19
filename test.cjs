// Exercise player transitions without a browser.
const assert=require('node:assert/strict')
const html=require('node:fs').readFileSync('demo.html','utf8')
class Element {
 children=[];dataset={};classList={toggle(){}}
 append(e){this.children.push(e)}
 replaceChildren(){this.children=[]}
 setAttribute(k,v){this[k]=v}
 scrollIntoView(){}
}
const elements={},window={},innerWidth=900
const document={getElementById:k=>elements[k]??=new Element(),createElement:()=>new Element(),createElementNS:()=>new Element()}
let tickFn
const requestAnimationFrame=f=>tickFn=f,cancelAnimationFrame=()=>tickFn=null
eval(html.split('<script>')[1].split('</script>')[0])
const el=document.getElementById
assert.equal(el('tabs').children.length,3)
el('play').onclick()
tickFn(performance.now()+1000)
assert(el('bar').value>0)
el('play').onclick()
assert.equal(tickFn,null)
el('risk').onclick()
assert.equal(el('heading').textContent,'Збій між записами')
assert.equal(el('panel').open,true)
el('back').onclick()
assert.equal(el('heading').textContent,'Повторна доставка')
el('play').onclick()
tickFn(performance.now()+30000)
assert.equal(el('next').disabled,true)
tickFn(performance.now()+30000)
assert.equal(el('bar').value,1)
el('play').onclick()
assert.equal(el('back').disabled,true)
