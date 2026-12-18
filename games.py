"""Pure game rules. Wallet amounts are whole bananas."""
from secrets import SystemRandom


rng = SystemRandom()
names = dict(roulette="🎰 Рулетка", dice="🎲 Кости", blackjack="🃏 Блэкджек",
             mines="💣 Мины", darts="🎯 Дартс", coin="🪙 Монетка",
             chest="🎁 Сундук", lucky="🍀 Лаки банан")
rules = {
    'roulette': '×2 — 45% · ×3 — 30% · ×5 — 15% · ×17 — 8% · ×50 — 2%',
    'dice': 'Сумма ×4 · чётность или сравнение с 7 ×2. На больше/меньше семёрка проигрывает.',
    'blackjack': 'Блэкджек ×2,5 · победа ×2 · ничья — возврат. Дилер берёт до 17. Туз даёт 1 или 11.',
    'mines': '1 / 3 / 5 мин. За каждую безопасную клетку сумма умножается на 1,2 / 1,5 / 2. Мина сжигает ставку.',
    'darts': 'Центр ×5 — 5% · кольцо ×2 — 20% · поле ×1,5 — 35% · мимо — 40%',
    'coin': '50/50. За верный ответ ×2, за 3-й подряд ×5, за 5-й ×15 и сброс серии.',
    'chest': 'Фиксированные призы независимо от ставки. 10 — 50% · 50 — 30% · 200 — 15% · 1 000 — 4% · 10 000 — 1%',
    'lucky': 'Пусто — 60% · 🍀 ×2 — 30% · 🍀🍀 ×5 — 9% · 🍀🍀🍀 ×20 — 1%'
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
    factor = {1:12,3:15,5:20}[len(r['bombs'])]
    n = len(r['opened'])
    return r['bet'] * factor**n // 10**n

ODDS={'roulette':[45,30,15,8,2],'chest':[50,30,15,4,1],'lucky':[60,30,9,1],'darts':[5,20,35,40]}
LABELS={'roulette':['×2','×3','×5','×17','×50'],'chest':['10 🍌','50 🍌','200 🍌','1 000 🍌','10 000 🍌'],'lucky':['Пусто','×2','×5','×20'],'darts':['Центр ×5','Кольцо ×2','Поле ×1,5','Мимо']}
def description(game,odds):
    if game not in ODDS:
        return rules[game]
    hint='Выбери один из трёх. Шансы одинаковы, приз не зависит от ставки.\n' if game=='chest' else 'Выбери карту. У всех трёх одинаковые шансы.\n' if game=='lucky' else ''
    return hint+' · '.join(f'{a} — {b}%' for a,b in zip(LABELS[game],odds[game]))

def deal(state, game, bet, choice, free=False, odds=ODDS):
    if choice not in dict((v,k) for k,v in choices(game)):
        raise ValueError('Выбери вариант на карточке.')
    if state.get('round') or not 10<=bet<=10000 or (not free and state['balance']<bet):
        raise ValueError('Проверь баланс, ставку и активную игру.')
    if free and (game!='roulette' or bet!=10):
        raise ValueError('Некорректный спин.')
    if not free:
        state['balance'] -= bet
    r = state['round'] = dict(game=game,bet=bet,free=free)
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
    if game=='roulette':
        m=rng.choices([2,3,5,17,50],odds[game])[0]
        r['reveal']=m
        return f'🎰 ×{m}',bet*m
    if game=='dice':
        a,b=rng.randint(1,6),rng.randint(1,6)
        n=a+b
        r['reveal']=[a,b]
        hit={'even':n%2==0,'odd':n%2==1,'lt':n<7,'gt':n>7}.get(choice,str(n)==choice)
        return f'{chr(9855+a)}  {chr(9855+b)}   {a} + {b} = {n}',bet*(4 if choice.isdigit() else 2)*hit
    if game=='coin':
        side=rng.randrange(2)
        r['reveal']=side
        n=state['coin']=state.get('coin',0)+1 if str(side)==choice else 0
        if n==5:
            state['coin']=0
        return ('Орёл','Решка')[side]+f' · серия {n}/5 '+('🟡'*n+'⚪'*(5-n)),bet*{0:0,3:5,5:15}.get(n,2)
    if game=='chest':
        prize=rng.choices([10,50,200,1000,10000],odds[game])[0]
        r['reveal']=prize
        return f'Сундук №{choice} открыт · {prize} 🍌',prize
    if game=='lucky':
        n=rng.choices(range(4),odds[game])[0]
        r['reveal']=n
        return f'Карта №{choice} · '+('🍀'*n or 'Пустая карта'),bet*[0,2,5,20][n]
    n=rng.choices(range(4),odds[game])[0]
    r['reveal']=n
    return ['Центр','Кольцо','Поле','Мимо'][n],bet*[10,4,3,0][n]//2

def advance(r,action):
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
    return f"Ты · {' '.join(p)} ({x})\nДилер · {' '.join(d)} ({y})",r['bet']*m//2

