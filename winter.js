const artKeys=['plinko','mines','dice','blackjack','chest','coin','darts','lucky','tower']
function heading(name,back='start'){
 let h=el('div','title')
 if(back){let b=btn('‹',()=>run(back),'back');b.setAttribute('aria-label','Назад');h.append(b)}
 h.append(el('h1','',name));main.append(h)
}
// Single-colour screen-print icons. Paths are local constants.
const prints={
 plinko:'<circle cx="50" cy="14" r="10"/><path d="M40 32l-14 15 18 16-13 16" fill="none" stroke="currentColor" stroke-width="7"/>'+[0,1,2,3].map(i=>Array.from({length:i+1},(_,j)=>'<circle cx="'+(50+(j-i/2)*23)+'" cy="'+(34+i*18)+'" r="6"/>').join('')).join(''),
 mines:'<path d="M43 6h14v42H43zM70 18l15 7-7 15-15-7zM82 45h14v14H82zM78 68l10 10-10 10-10-10zM43 83h14v14H43zM13 78l10-10 10 10-10 10zM3 45h16v14H3zM14 23l10-10 11 11-10 10z"/><circle cx="50" cy="52" r="35"/><path d="M30 48Q31 35 46 32" stroke="var(--paper)" stroke-width="8" fill="none"/>',
 dice:'<rect x="13" y="13" width="74" height="74" rx="13"/>'+[[32,32],[68,32],[50,50],[32,68],[68,68]].map(([x,y])=>'<circle cx="'+x+'" cy="'+y+'" r="7" fill="var(--paper)"/>').join(''),
 blackjack:'<path d="M4 22L43 6l6 10-28 5 8 61zM27 15h61v76H27z" fill-rule="evenodd"/><path d="M58 30Q18 65 52 64L46 75H70L63 64Q98 65 58 30" fill="var(--paper)"/>',
 chest:'<path d="M8 29L20 14H80L92 29V45H62V38H38V45H8ZM8 53H38V65H62V53H92V86H8ZM45 45H55V58H45Z"/>',
 coin:'<circle cx="50" cy="50" r="42"/><circle cx="50" cy="50" r="33" fill="none" stroke="var(--paper)" stroke-width="4"/><path d="M50 22l7 19 21 1-16 13 5 20-17-11-18 11 6-20-16-13 21-1z" fill="var(--paper)"/>',
 darts:'<g fill="none" stroke="currentColor" stroke-width="9"><circle cx="43" cy="56" r="35"/><circle cx="43" cy="56" r="17"/><path d="M42 57L81 18"/></g><path d="M64 33V16L83 1V17H99L82 34Z"/>',
 lucky:'<path d="M49 42C0 26 45-13 50 14C69-11 94 27 56 45C80 0 116 51 85 51C108 71 69 94 54 55C87 94 37 110 46 81C22 102 10 64 43 53C9 86-7 39 15 48C-1 20 35 14 49 42Z"/>',
 tower:'<path d="M8 39L50 5 92 39V51H80V90H58V61H42V90H20V51H8Z"/><path d="M37 39h26" stroke="var(--paper)" stroke-width="8"/>'
}
function scene(key){
 const i=el('i','print')
 i.setAttribute('aria-hidden','true')
 i.innerHTML='<svg viewBox="0 0 100 100" fill="currentColor">'+prints[key]+'</svg>'
 return i
}
function gameTitle(key){return state.games.find(g=>g[1]===key)?.[0].split(' ').slice(1).join(' ')||'Партия'}
function home(){
 if(state.active)main.append(btn('Продолжить',()=>run('resume'),'full gold tight'))
 let bar=el('div','shortcuts')
 bar.append(btn('Бонус ↗',()=>run('bonus')),btn('Лидеры ↗',()=>run('leaders')))
 let grid=el('div','lobby'),keys=artKeys.filter(k=>state.games.some(g=>g[1]===k))
 keys.forEach((key,i)=>{
  let tile=btn('',()=>run(key),'tile')
  tile.style.setProperty('--delay',i*28+'ms')
  tile.append(scene(key),el('b','',key==='lucky'?'Лаки':gameTitle(key)));grid.append(tile)
 })
 main.append(grid,bar,el('p','note','18+  ·  Игровые баллы без вывода'))
 if(!keys.length)main.append(el('p','panel','Сейчас все игры отключены.'))
}
function controls(items){
 let grid=el('div','grid')
 items.forEach(([label,a],i)=>{
  let b=btn(label,()=>run(a),'cell')
  if(i===items.length-1&&items.length%2)b.classList.add('full')
  if(items.length===1||label==='Ещё раз')b.classList.add('gold')
  grid.append(b)
 })
 main.append(grid)
}
function stake(key){
 let box=el('div','stake'),f=el('form'),n=el('input'),grid=el('div','grid')
 Object.assign(n,{type:'number',inputMode:'numeric',min:10,max:10000,value:10,required:true})
 n.setAttribute('aria-label','Ставка в бананах')
 f.append(n,btn('−',()=>n.stepDown(),'tiny'),btn('+',()=>n.stepUp(),'tiny'))
 f.onsubmit=e=>{e.preventDefault();run(key+' '+n.value)}
 for(const [label,a] of state.buttons)if(a.startsWith(key+' '))grid.append(btn(label,()=>n.value=a.split(' ')[1]))
 box.append(f,grid,btn('Далее',()=>f.requestSubmit(),'gold'));main.append(box)
}
function field(r,action){
 let grid=el('div','grid field')
 for(let i=0;i<25;i++){
  const found=r.opened.includes(i),bomb=r.bombs?.includes(i),cmd='move '+i
  let b=btn(found||bomb?'':'·',()=>run(cmd),found?'found':bomb?'bomb':'')
  b.setAttribute('aria-label','Клетка '+(i+1)+(found?' открыта':bomb?' мина':''))
  if(bomb)b.append(scene('mines'));else if(found)b.append('✦')
  if(cmd===action)b.classList.add('fresh')
  b.disabled=found||!!r.bombs
  grid.append(b)
 }
 const take=state.buttons.find(([,a])=>a==='move take')
 if(take)grid.append(btn(take[0],()=>run(take[1]),'full'))
 main.append(grid)
}
function arena(r,action){
 if(r.game==='mines')return field(r,action)
 let box=el('div','arena'),v=r.value
 if(r.game==='blackjack'){
  for(const [label,cards] of [['Дилер',state.turn?[...r.dealer,'?']:r.dealer],['Вы',r.player]]){
   let hand=el('div','hand')
   cards.forEach((c,i)=>{
    let card=el('span','card'+(/[♥♦]/.test(c)?' red':''),c)
    if(action==='move hit'&&(label==='Дилер'||i<cards.length-1))card.style.animation='none'
    hand.append(card)
   })
   box.append(el('small','',label),hand)
  }
 }else if(r.game==='plinko'){
  let board=el('div','plank'),x=50,frames=[{left:'50%',top:'0%'}]
  for(let row=0;row<8;row++){
   for(let j=0;j<=row;j++){
    let peg=el('i','peg')
    peg.style.left=(50+(j-row/2)*11)+'%';peg.style.top=(row*10+9)+'%';board.append(peg)
   }
   x+=v[row]?5.5:-5.5
   frames.push({left:x+'%',top:((row+1)*10)+'%'})
  }
  let ball=el('i','orb')
  ball.style.left=x+'%';ball.style.top='80%';board.append(ball)
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches)ball.animate(frames,{duration:1550,easing:'ease-in'})
  let slots=el('div','slots')
  ;[6,2.5,1.4,.75,.4,.75,1.4,2.5,6].forEach((m,i)=>slots.append(el('b',i===v.reduce((a,b)=>a+b)?'hit':'',String(m))))
  board.append(slots);box.append(board)
 }else if(r.game==='tower'){
  let tower=el('div','floors')
  for(let i=7;i>=0;i--){
   const row=el('div','floor'),step=r.path[i],active=state.turn&&i===r.path.length
   row.append(el('small','',String(i+1)))
   for(let j=0;j<3;j++){
    let b=btn(step?(step[1]===j?'💥':step[0]===j?'🍌':'·'):'🏠',()=>run('move '+j),active?'live':'')
    b.disabled=!active;b.setAttribute('aria-label','Этаж '+(i+1)+' дом '+(j+1));row.append(b)
   }
   tower.append(row)
  }
  box.append(tower)
 }else if(r.game==='dice'){
  let pair=el('div','dice')
  for(let n of v)pair.append(el('span','die',String.fromCodePoint(9855+n)))
  box.append(pair)
 }else if(r.game==='darts'){
  let target=el('div','shot'),dart=el('span','','↙')
  dart.style.left=[66,88,113,146][v]+'px';dart.style.top='32px';target.append(dart);box.append(target)
 }else{
  let icon={coin:6,lucky:8,chest:7}[r.game]
  box.append(pic('/emoji/'+icon+'.png','turn'),el('b','turnLabel',r.game==='coin'?['Орёл','Решка'][v]:r.game==='lucky'?'🍀'.repeat(v)||'Пусто':num(v)+' 🍌'))
 }
 main.append(box)
}
function playScreen(action){
 let r=state.turn||state.reveal
 let key=r?.game||action.split(' ')[0]
 if(!artKeys.includes(key))return false
 let panel=el('div','panel')
 if(r){
  heading(gameTitle(key))
  if(state.turn){
   let stats=el('div','summary')
   for(const [label,value] of [['Ставка',r.bet+' 🍌'],...(key==='mines'?[['Мин',r.count],['Открыто',r.opened.length]]:[])]){
    let item=el('div');item.append(el('small','',label),el('b','',value));stats.append(item)
   }
   main.append(stats)
  }
  arena(r,action)
  if(state.reveal){
   panel.classList.add('reveal')
   panel.style.setProperty('--wait',(({plinko:1.55,mines:0,blackjack:.35,darts:.55})[key]??.75)+'s')
   let delta=r.prize-r.cost
   panel.append(el('div','result',(delta>0?'+':'')+num(delta)+' 🍌'))
  }
  if(key==='mines'&&state.turn){
   panel.append(el('p','',state.text.split('\n')[0].split(' · ').pop().replace('шанс безопасного хода ','Безопасный ход · ')))
  }else if(state.reveal){
   panel.append(el('p','',state.text.split('\n')[0].split(' · ').slice(1).join(' · ')+'\nВыплата '+num(r.prize)+' 🍌'))
  }else panel.append(el('p','',state.text))
  main.append(panel)
  if(state.turn&&key==='tower')controls(state.buttons.filter(([,a])=>a==='move take'))
  else if(!state.turn||key!=='mines')controls(state.buttons)
  return true
 }
 const choices=state.buttons.filter(([,a])=>a.startsWith('play '))
 if(!choices.length&&!state.buttons.some(([,a])=>a.startsWith(key+' ')))return false
 heading(gameTitle(key),choices.length?key:'start')
 let lines=state.text.split('\n')
 let details=el('details','panel'),summary=el('summary','',choices.length?'Ставка '+action.split(' ')[1]+' 🍌 · Правила':'Правила и шансы')
 details.open=!choices.length
 details.append(summary,el('p','',lines.slice(1,choices.length?-1:-2).join('\n')))
 main.append(details)
 if(choices.length)controls(choices)
 else stake(key)
 return true
}
