"""Item vocabulary for shop research. Classification is by observed description text, not by cards.json flags
(cards.json marks several knowers such as 奸细, 背叛者, 全成就者 as knower=False)."""
import re

LAGERS = {'孤独拉格': '散证', '琥珀拉格': '成对', '双料拉格': '双发', '三花拉格': '三方', '同心拉格': '同族',
          '五月拉格': '连环', '烟熏拉格': '三二互证', '四彩拉格': '四家族', '完美拉格': '族中秘闻'}

# 火漆印章 consumables. Each one was checked against its shop description (为N张选定传闻添加…, 转换为…花色,
# 摧毁最多2张, 秘密线索数量加倍).
SEALS = {'振翅', '衰变', '炼金', '献礼', '生息', '赋权', '矫饰', '取悦', '趋光', '溢流', '结晶', '升格', '嬗变',
         '机遇', '威慑', '枷锁', '熄迹', '宽容', '?印章'}

RARITY = {'普通': 1, '罕见': 2, '稀有': 3, '至高': 4}

ALIAS = {'结品': '结晶', '威镊': '威慑', '柳锁': '枷锁', '李生之冠': '孪生之冠', '擅变': '嬗变', '烟中拉格': '烟熏拉格',
         '荣见': '罕见', '变': '?印章'}

JUNK = {'香'}  # decorative glyph OCR'd next to seal icons


def norm(token):
    """Return (kind, name). kind: lager / seal / knower / rarity / junk."""
    t = token.strip()
    if re.search(r'普通$', t) and len(t) <= 8:  # '《 0 一普通', '0 普通': rarity tag with OCR debris
        return 'rarity', '普通'
    t = re.sub(r'[^一-鿿?]', '', t)
    t = ALIAS.get(t, t)
    if not t or t in JUNK or len(t) < 2 and t != '?':
        return 'junk', t
    if t in RARITY:
        return 'rarity', t
    if t in LAGERS:
        return 'lager', t
    if t in SEALS:
        return 'seal', t
    if 'Cheat' in token or '使用' in t:
        return 'junk', t
    return 'knower', t


def parse_items(tokens):
    """Logged title tokens (OCR order) -> list of dict(name, kind, rarity). A rarity tag belongs to the knower before it."""
    items = []
    for tok in tokens:
        kind, name = norm(tok)
        if kind == 'junk':
            continue
        if kind == 'rarity':
            if items and items[-1]['kind'] == 'knower' and items[-1]['rarity'] is None:
                items[-1]['rarity'] = name
            continue
        items.append(dict(name=name, kind=kind, rarity=None))
    return items
