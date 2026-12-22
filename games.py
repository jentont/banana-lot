"""Pure game rules. Wallet amounts are whole bananas."""
from secrets import SystemRandom


rng = SystemRandom()
names = dict(plinko="⭐ Плинко", tower="🏠 Tower", dice="🎲 Кости", blackjack="🃏 Блэкджек",
             mines="💣 Мины", darts="🎯 Дартс", coin="🪙 Монетка",
             chest="🎁 Сундук", lucky="🍀 Лаки банан", slots="🎰 Слоты")
PLINKO=(600,250,140,75,40,75,140,250,600)
PAYOUT={'chest':[0,100,200,400,800],'lucky':[0,150,350,1200],'darts':[400,170,110,0]}
SYMBOLS=('🍌','🍒','🍋','⭐','💎','7️⃣')
rules = {
    'slots':'Три независимых барабана по 6 равновероятных символов. 777 — джекпот ×50 (1 из 216). Другие тройки ×4, ровно два одинаковых ×1,5, разные ×0. Выплата округляется вниз.',
    'plinko': '8 отскоков, влево и вправо по 50%. Лунки слева направо — ×6 · 2,5 · 1,4 · 0,75 · 0,4 · 0,75 · 1,4 · 2,5 · 6.',
    'tower': '8 этажей по три домика. Один из трёх опасен. После n пройденных этажей выплата ×0,94 × 1,5ⁿ. Забирай после любого этажа.',
    'coin':'Орёл или решка — 50/50. Верный прогноз ×1,9.',
    'dice': 'Точная сумма ×5,5 · чётность ×1,9 · больше или меньше 7 ×2,2 (7 проигрывает).',
    'blackjack': 'Блэкджек ×2,2 · победа ×1,9 · ничья — возврат. Дилер берёт до 17. Туз даёт 1 или 11.',
    'mines': '1, 3 или 5 мин. Выплата — 94% ставки, делённые на вероятность пройти весь выбранный путь. Мина сжигает ставку.',
}

def choices(game):
    if game in ('chest','lucky'):
        return [(('🎁 Сундук ' if game=='chest' else '🂠 Карта ')+str(i),str(i)) for i in range(1,4)]
    if game == 'dice':
        return [('Чёт','even'),('Нечёт','odd'),('< 7','lt'),('> 7','gt')] + [(str(i),str(i)) for i in range(2,13)]
    if game == 'coin':
        return [('Орёл','0'),('Решка','1')]
    if game == 'mines':
        return [('1 мина','1'),('3 мины','3'),('5 мин','5')]
    return [('Играть','go')]

def score(hand):
    total = sum(11 if c[0]=='A' else 10 if c[0] in 'KQJ1' else int(c[0]) for c in hand)
    for c in hand:
        if total>21 and c[0]=='A':
            total -= 10
    return total

def mine_value(r):
    from math import comb
    n=len(r['opened'])
    m=len(r['bombs'])
    if r.get('legacy'):
        return r['bet']*{1:12,3:15,5:20}[m]**n//10**n
    return r['bet']*94*comb(25,n)//(100*comb(25-m,n))

def tower_value(r,n):
    return r['bet']*94*3**n//(100*2**n)

ODDS={'chest':[50,30,15,4,1],'lucky':[60,30,9,1],'darts':[5,20,35,40]}
LABELS={k:[f'×{v/100:g}' for v in values] for k,values in PAYOUT.items()}
LABELS['darts']=[a+' '+b for a,b in zip(['Центр','Кольцо','Поле','Мимо'],LABELS['darts'])]
def description(game,odds):
    if game not in ODDS:
        return rules[game]
    hint='Выбери один из трёх. Шансы одинаковы.\n' if game=='chest' else 'Выбери карту. У всех трёх одинаковые шансы.\n' if game=='lucky' else ''
    return hint+' · '.join(f'{a} — {b}%' for a,b in zip(LABELS[game],odds[game]))

def deal(state, game, bet, choice, free=False, odds=ODDS):
    if choice not in dict((v,k) for k,v in choices(game)):
        raise ValueError('Выбери вариант на карточке.')
    if state.get('round') or not 10<=bet<=10000 or (not free and state['balance']<bet):
        raise ValueError('Проверь баланс, ставку и активную игру.')
    if free and (game not in ('slots','lucky') or bet!=30):
        raise ValueError('Неверный бесплатный спин.')
    if not free:state['balance'] -= bet
    r = state['round'] = dict(game=game,bet=bet,free=free,version=2)
    if game=='slots':
        reels=r['reveal']=[rng.choice(SYMBOLS) for _ in range(3)]
        jackpot=reels==[SYMBOLS[-1]]*3
        factor=100 if jackpot else {1:8,2:3,3:0}[len(set(reels))]
        return ' │ '.join(reels)+(' · ДЖЕКПОТ ×50' if jackpot else ''),bet*factor//2
    if game=='tower':
        r['path']=[]
        return
    if game=='plinko':
        path=r['reveal']=[rng.randrange(2) for _ in range(8)]
        slot=sum(path)
        return f'Лунка {slot+1} · ×{PLINKO[slot]/100:g}',bet*PLINKO[slot]//100
    if game=='mines':
        r.update(bombs=rng.sample(range(25),int(choice)),opened=[])
        return
    if game=='blackjack':
        deck=[rank+s for rank in '2 3 4 5 6 7 8 9 10 J Q K A'.split() for s in '♠♥♦♣']
        rng.shuffle(deck)
        r.update(player=deck[:2],dealer=deck[2:4],deck=deck[4:])
        if 21 in (score(r['player']),score(r['dealer'])):
            return advance(r,'stand')
        return
    if game=='dice':
        a,b=rng.randint(1,6),rng.randint(1,6)
        n=a+b
        r['reveal']=[a,b]
        hit={'even':n%2==0,'odd':n%2==1,'lt':n<7,'gt':n>7}.get(choice,str(n)==choice)
        return f'{chr(9855+a)}  {chr(9855+b)}   {a} + {b} = {n}',bet*(55 if choice.isdigit() else 19 if choice in ('even','odd') else 22)*hit//10
    if game=='coin':
        side=rng.randrange(2)
        r['reveal']=side
        return ('Орёл','Решка')[side],bet*19//10 if str(side)==choice else 0
    if game=='chest':
        prize=bet*rng.choices(PAYOUT[game],odds[game])[0]//100
        r['reveal']=prize
        return f'Сундук №{choice} открыт · {prize} 🍌',prize
    n=rng.choices(range(4),odds[game])[0]
    r['reveal']=n
    prize=bet*PAYOUT[game][n]//100
    if game=='lucky':
        return f'Карта №{choice} · '+('🍀'*n or 'Пустая карта'),prize
    return ['Центр','Кольцо','Поле','Мимо'][n],prize

def advance(r,action):
    if r['game']=='tower':
        n=len(r['path'])
        if action=='take' and n:return 'Забрано на этаже '+str(n),tower_value(r,n)
        if action not in ('0','1','2'):raise ValueError('Выбери домик.')
        danger=rng.randrange(3)
        r['path'].append([int(action),danger])
        if int(action)==danger:return f'Ловушка на этаже {n+1}',0
        if n==7:return 'Башня пройдена!',tower_value(r,8)
        return
    if r['game']=='mines':
        if action=='take' and r['opened']:
            return '💰 Забрано',mine_value(r)
        if not action.isdigit() or int(action) not in range(25) or int(action) in r['opened']:
            raise ValueError('Выбери закрытую клетку.')
        i=int(action)
        if i in r['bombs']:
            return f'💥 Мина в клетке {i+1}',0
        r['opened'].append(i)
        if len(r['opened'])+len(r['bombs'])==25:
            return 'Поле пройдено!',mine_value(r)
        return
    p,d=r['player'],r['dealer']
    if action=='hit':
        p.append(r['deck'].pop())
        if score(p)<21:
            return
    elif action!='stand':
        raise ValueError('Неверный ход.')
    x=score(p)
    natural=x==21 and len(p)==2
    while not natural and x<=21 and score(d)<17:
        d.append(r['deck'].pop())
    y=score(d)
    m=0 if x>21 else 2 if x==y else 5 if natural else 4 if y>21 or x>y else 0
    if r.get('version')==2:
        return f"Ты · {' '.join(p)} ({x})\nДилер · {' '.join(d)} ({y})",r['bet']*{0:0,2:10,4:19,5:22}[m]//10
    return f"Ты · {' '.join(p)} ({x})\nДилер · {' '.join(d)} ({y})",r['bet']*m//2

