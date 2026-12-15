"""Foreground-only red vine driver. No reward, refill, seal or endless actions."""
import os,sys,time,re,json,ctypes
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
import game,look,advise,capture,recog
from act import act
from PIL import Image
LAST='';CLICKS=0
def log(*a):
    global LAST
    msg=time.strftime('%H:%M:%S ')+' '.join(map(str,a))
    msg=re.sub(r'(?i)UID\s*[:：]?\s*\d+','UID:****',msg)  # never log the account UID
    LAST=msg[9:]
    try:print(msg,flush=True)
    except (UnicodeError,OSError,ValueError):pass  # console code page (e.g. cp950) may lack a character
    with (root/'auto.log').open('a',encoding='utf8') as f:print(msg,file=f)
def save(st):
    tmp=root/'next.json'
    tmp.write_text(json.dumps(st,ensure_ascii=False,indent=1),encoding='utf8')
    tmp.replace(root/'state.json')
def check():
    u=ctypes.windll.user32
    if (root/"card.stop").exists() or u.GetAsyncKeyState(119)&0x8001:raise SystemExit('F8')
    h=capture.find_window();b=capture.client_rect(h)
    if u.IsIconic(h) or (b['width'],b['height'])!=(1920,1080):raise SystemExit('游戏最小化或尺寸变化')  # background mode: game may be covered
def click(x,y,delay=.7):
    global CLICKS
    check();act('click',x,y);CLICKS+=1;time.sleep(delay)
def text(lines):return '|'.join(l['t'].replace(' ','').replace('／','/') for l in lines)
def num(box):return game.read_num(box,grab=False)
from strategy import plan
def hand(st,ls):
    status,_=game.status(ls);rnd=status.get('round') or st.get('banner')
    if not rnd:raise SystemExit('回合未识别')
    if st.get('selecting'):
        reset=next((l for l in ls if l['t'].strip()=='重置' and abs(l['cx']-350)<65 and abs(l['cy']-810)<40),None)
        if reset:
            log('选牌异常，重置后重新识别')
            click(reset['cx'],reset['cy'])
        st.pop('selecting');save(st)
        return
    a,h=game.hand()
    if not h:return
    if len(h)<5 or any(c['rank_conf']<.8 or c['suit_conf']<.6 for c in h):
        st['unsure']=st.get('unsure',0)+1  # cards still dealing in: re-read a few times before giving up
        if st['unsure']<8:time.sleep(.8);return
        raise SystemExit('手牌不确定')
    st['unsure']=0
    if any(c['selected'] for c in h):raise SystemExit('已选牌，检查状态')
    cards=[c['card'] for c in h]
    if st.get('cur_round')!=rnd:
        st.update(cur_round=rnd,disc=st['max_disc'],plays=st['max_plays'],pred=0,seen=[])
    for key,target in [('plays','plays'),('discards','disc')]:
        if status.get(key,'').isdigit() and 0<=int(status[key])<=7:
            st[target]=int(status[key])
    if st['plays']<1:raise SystemExit('无出牌次数')
    me=num((1576,137,1656,177))
    r,n=rnd.split('/')
    box=(1803,137,1900,177)
    opp=num(box)
    # A boss can exceed the previous target by several times. Never synthesize a score.
    if st.get('verified_round') != rnd or opp != st.get('verified_target'):
        confirm=game.read_num(box,grab=True)
        if not opp or opp<100 or confirm!=opp:raise SystemExit('目标分未确认')
        st.update(verified_round=rnd,verified_target=opp)
        log('目标已核对',rnd,opp)
    if me is None or me!=st.get('pred',0):
        check_me=game.read_num((1576,137,1656,177),grab=True)
        if me is None or check_me!=me:raise SystemExit('我方分数未确认')
    if me>=opp:
        st['won_wait']=st.get('won_wait',0)+1  # win screen still animating in: wait, but never silently forever
        if st['won_wait']>10:raise SystemExit('分数异常（我方>=对方但没出胜利画面）')
        time.sleep(1.2);return
    st['won_wait']=0
    st['last_play']=st['plays']==1
    st['targets'].setdefault(n,{})[r]=opp
    action,idx,best=plan(cards,st,opp-me)
    log(rnd,me,'/',opp,'出弃',st['plays'],st['disc'],' '.join(cards),best['牌型'],best['分数'],action,idx)
    check()
    if [c['card'] for c in game.hand(False)[1]]!=cards:raise SystemExit('手牌变化')
    st['selecting']=True;save(st)
    game.select(idx)
    st.pop('selecting')
    if action=='play':
        click(*game.PLAY_BTN,.2)
        for k in st['knowers']:
            if k['name']=='双射之冠' and best['牌型'] in ('成对','双发','三方','三二互证','四家族'):k['red']=k.get('red',0)+8
            if k['name']=='饱和集' and len(best['计分牌'])==5:k['red']=k.get('red',0)+4
        st['pred']=me+best['分数'];st['plays']-=1
        st.setdefault('played',{});st['played'][best['牌型']]=st['played'].get(best['牌型'],0)+1
    else:
        click(*game.DISC_BTN,.2);st['disc']-=1
    st.setdefault('seen',[]).extend(cards[i-1] for i in idx)
    st['last_discards']=st['disc'];save(st)
    time.sleep(2.6 if action=='play' else 1.0)  # hand() re-reads if cards are still moving
def shop(st,ls):
    import market,auto
    for turn in range(7):
        check()
        ls=look.look()[0];t=text(ls)
        if '桌边服务' not in t or '下一回合' not in t or '领取' in t or '确认' in t:return False
        money=game.money()
        count=re.search('知情者([0-9])/([0-9])',t)
        if count and int(count[1])==len(st['knowers'])+1 and st.get('pending'):  # bought, but the script was stopped before recording it
            st['knowers'].append(st['pending']);log('补记知情者',st['pending']['name']);st['pending']=None
        while count and int(count[1])>len(st['knowers']):  # unknown extra knower: keep a placeholder so play goes on
            st['knowers'].append(dict(id='named',name='未知知情者'));log('补记未知知情者')
        if count and int(count[1])<len(st['knowers']):st['knowers']=st['knowers'][:int(count[1])];log('知情者按屏幕修正',count[1])
        if count and int(count[1])!=len(st['knowers']):
            log('知情者数量不符',t);return False
        if count:st['slots']=int(count[2])
        save(st)
        rows=market.offers(st,ls)
        log('商店',money,[l['t'] for l in ls if min(abs(l['cy']-309),abs(l['cy']-531))<10],[(r[0],r[1]) for r in rows])
        if money is None:time.sleep(.8);money=game.money()  # label sometimes unreadable right after a purchase
        if money is None and turn>0:return True  # already shopped this round: just go on to the next round
        if money is None or money>150:log('停止，钱读不到',money);return False
        for w,n,x,y,rec in rows:
            cost=auto.price((x,y))
            if cost==99:
                log('价格未识别，跳过',n)
                continue
            if cost>money or not 1<=cost<=18 or (money-cost<5 and w<10):continue
            if rec and not count:continue
            verify=look.look()[0]
            if not any(row[1:4]==(n,x,y) for row in market.offers(st,verify)) or '下一回合' not in text(verify):return False
            st['pending']=rec;save(st)  # remembered in case we are stopped before the purchase is recorded
            click(x,y,1.25)
            after=game.money()
            if after!=money-cost:
                time.sleep(.9);after=game.money()
            if after is None:  # money label unreadable: the offer vanishing from its slot proves the purchase
                gone=not any(row[1:4]==(n,x,y) for row in market.offers(st,look.look()[0]))
                if gone:after=money-cost;log('钱读不到，商品已消失，视为买入',n)
            if after!=money-cost:log('交易待核实',money,n,cost,after);return False
            if rec:
                st['knowers'].append(rec)
            else:
                h,b,r=market.LAGER[n];a,c=st['levels'].get(h,advise.BASE[h]);st['levels'][h]=[a+b,c+r]
            st['pending']=None;st.setdefault('owned',[]).append(n);save(st);log('买入',n,cost,after,rec)
            break
        else:
            if money>=23 and turn<3 and any(l['t'].strip()=='更换' and abs(l['cx']-748)<25 for l in ls):
                click(748,967,1.55)
                if game.money()==money:log('更换未确认');return False
                continue
            return any(l['t'].replace(' ','')=='下一回合' and abs(l['cx']-1203)<25 and abs(l['cy']-967)<20 for l in ls)
    return False

def run():
    st=advise.load_state();idle=time.monotonic()
    while time.monotonic()-idle<24:
        check();ls=look.look()[0];t=text(ls)
        if '购买铁币' in t or '补充' in t or '行程不足' in t:
            b=next((l for l in ls if l['t'].strip()=='取消'),None)
            if b:click(b['cx'],b['cy'])
            return log('停止，补充提示')
        if '竞秘失败' in t or '领取奖励' in t or '重新挑战' in t or '红藤尽头' in t or '结算' in t:
            return log('停止，结算',t[:250])
        if '桌边服务' in t and '下一回合' in t:
            if not shop(st,ls):return
            click(1203,967,1.3)
        elif '回合开始' in t and '对手得分' in t:
            m=re.search(r'回合(\d+/\d+)',t)
            if m:st['banner']=m[1]
            click(960,300,.9)
        elif '剩余出牌次数' in t or ('胜利奖励' in t and '秘密线索' in t):
            for k in st['knowers']:
                if k['name']=='苦修' and st['disc']>=3:k['mult']=round(k.get('mult',1)+.3,2)
            save(st)
            log('胜利',st.get('cur_round'));click(960,250,1.0)  # clue/victory page: skip at once
        elif ('出牌' in t or '弃牌' in t) and ('对方' in t or '火漆' in t) and '回合' in t:
            hand(st,ls)
        else:
            time.sleep(.55);continue
        idle=time.monotonic()
    log('停止，无法确认界面',t[:300])
if __name__=='__main__':
    try:run()
    except SystemExit as e:log('停止',e)

