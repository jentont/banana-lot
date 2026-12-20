const artKeys=['plinko','mines','dice','blackjack','chest','coin','darts','lucky','tower','slots']
function snow(){
 const canvas=q('#flakes'),ctx=canvas.getContext('2d'),motion=matchMedia('(prefers-reduced-motion: reduce)')
 if(!ctx)return
 const dots=Array.from({length:54},()=>[Math.random(),Math.random(),.45+Math.random()*1.25])
 let frame,last=0
 function tick(t){
  if(t-last>32){
   last=t
   const w=canvas.width,h=canvas.height
   ctx.clearRect(0,0,w,h);ctx.fillStyle='#ffcf5aa8'
   for(const [x,y,r] of dots){
    ctx.beginPath();ctx.arc(w*x+Math.sin(t/1600+y*40)*10,(h*y+t*.022*r)%h,r,0,Math.PI*2);ctx.fill()
   }
  }
  frame=requestAnimationFrame(tick)
 }
 function reset(){
  cancelAnimationFrame(frame);canvas.width=canvas.clientWidth;canvas.height=canvas.clientHeight
  if(!motion.matches&&!document.hidden)frame=requestAnimationFrame(tick)
 }
 addEventListener('resize',reset);document.addEventListener('visibilitychange',reset);motion.addEventListener('change',reset);reset()
}
function heading(name,back='start'){
 let h=el('div','title')
 if(back){let b=btn('‹',()=>run(back),'back');b.setAttribute('aria-label','Назад');h.append(b)}
 h.append(el('h1','',name));main.append(h)
}
function scene(key){
 let n=artKeys.indexOf(key),i=el('i','scene')
 i.style.setProperty('--pos',(n%2)*100+'% '+Math.floor(n/2)*25+'%')
 return i
}
function gameTitle(key){return state.games.find(g=>g[1]===key)?.[0].split(' ').slice(1).join(' ')||'Партия'}
function home(){
 heading('Главная',false)
 if(state.active)main.append(btn('Продолжить партию',()=>run('resume'),'full gold tight'))
 const gift=btn('',()=>run('bonus'),'bonus')
 gift.append(pic('/emoji/7.png','icon'),'Ежедневные бонусы',el('span','','›'))
 let grid=el('div','lobby'),keys=artKeys.filter(k=>state.games.some(g=>g[1]===k))
 keys.forEach((key,i)=>{
  let size=i===keys.length-1&&i%2===0?'strip':[0,3].includes(i%4)?'wide':''
  let tile=btn('',()=>run(key),'tile '+size)
  tile.style.setProperty('--delay',i*45+'ms')
  let star=el('i','glint','✦');star.setAttribute('aria-hidden','true')
  tile.append(scene(key),star,el('b','',gameTitle(key)));grid.append(tile)
 })
 main.append(gift,grid)
 let shortcuts=el('div','grid shortcuts')
 shortcuts.append(btn('🏆 Лидеры',()=>run('leaders'),'cell'),btn('Вывод',()=>run('withdraw'),'cell'))
 main.append(shortcuts,el('p','note','18+ · Заявки на вывод от 500 🍌'))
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
 box.append(f,grid,btn('Выбрать ставку',()=>f.requestSubmit(),'gold'));main.append(box)
}
function field(r,action){
 let grid=el('div','grid field')
 for(let i=0;i<25;i++){
  const found=r.opened.includes(i),bomb=r.bombs?.includes(i),cmd='move '+i
  let b=btn(found||bomb?'':'·',()=>run(cmd),found?'found':bomb?'bomb':'')
  b.setAttribute('aria-label','Клетка '+(i+1)+(found?' банан':bomb?' мина':''))
  if(found||bomb)b.append(pic('/emoji/'+(found?0:4)+'.png','icon'))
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
 if(r.game==='slots'){
  const machine=el('div','machine')
  v.forEach((value,i)=>{
   const reel=el('div','reel'),strip=el('div','reelStrip')
   strip.style.setProperty('--duration',(.8+i*.32)+'s')
   for(const symbol of ['🍌','🍒','🍋','⭐','💎','7️⃣','🍌','🍒','🍋','⭐',value])strip.append(el('span','',symbol))
   reel.append(strip);machine.append(reel)
  })
  box.append(machine)
 }else if(r.game==='blackjack'){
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
   panel.style.setProperty('--wait',(({slots:1.45,plinko:1.55,mines:0,blackjack:.35,darts:.55})[key]??.75)+'s')
   let delta=r.prize-r.cost
   if(delta!==0)panel.append(pic('/assets/gold/'+(delta>0?'win':'loss')+'.png','banner'))
   panel.append(el('div','result',(delta>0?'+':'')+num(delta)+' 🍌'))
  }
  panel.append(el('p','',state.text));main.append(panel)
  if(state.turn&&key==='tower')controls(state.buttons.filter(([,a])=>a==='move take'))
  else if(!state.turn||key!=='mines')controls(state.buttons)
  return true
 }
 const choices=state.buttons.filter(([,a])=>a.startsWith('play '))
 if(!choices.length&&!state.buttons.some(([,a])=>a.startsWith(key+' ')))return false
 heading(gameTitle(key),choices.length?key:'start')
 let poster=pic('/assets/gold/'+key+'.png','poster')
 let lines=state.text.split('\n')
 panel.append(poster,el('p','',(choices.length?lines:lines.slice(1,-1)).join('\n')));main.append(panel)
 if(choices.length)controls(choices)
 else stake(key)
 if(key==='slots')main.append(btn('🎰 Джекпот',()=>run('jackpot'),'cell full'))
 return true
}
