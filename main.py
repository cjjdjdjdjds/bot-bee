"""🐝 Пчелка — игровой бот ВКонтакте.
Профиль · валюта · кланы и битвы · бизнесы · дома · машины · VIP · админ-панель с ролями.
Хранилище: Turso (HTTP API). Зависимости: aiohttp, Pillow (картинки для «Дурака»)."""
import asyncio
import hashlib
import json
import logging
import os
import random
import re
import secrets
import sys
import time
from collections import defaultdict

import aiohttp
from aiohttp import web


# ═════════════════════════ Конфигурация ═════════════════════════
def env(name):
    v = os.environ.get(name, "").strip()
    if not v or v.startswith("ВСТАВЬ"):
        sys.exit(f"❌ Не задана переменная окружения {name} (задайте её в настройках хостинга)")
    return v


DB_URL, DB_TOKEN = env("URL"), env("TOKEN")
VK_TOKEN, VK_ID, OWNER = env("VK_TOKEN"), abs(int(env("VK_ID"))), int(env("ADMIN_ID"))


def opt(name):
    v = os.environ.get(name, "").strip()
    return "" if v.startswith("ВСТАВЬ") else v


# Callback API (для хостингов, которые усыпляют приложение). Если VK_CONFIRM пуст — работает Long Poll.
VK_CONFIRM, VK_SECRET = opt("VK_CONFIRM"), opt("VK_SECRET")

API_V = "5.199"
CUR = "🍯"                      # валюта — «мёд»
PERM_TS = 4_102_444_800         # «навсегда» (2100 год)
START_MONEY = 5_000
BIZ_CAP_H = 12                  # сколько часов копится доход бизнеса
BIZ_MAX_LVL = 5
CLAN_PRICE = 100_000
VIP_PRICES = {7: 600_000, 30: 2_000_000}
LIKE_REWARD, COMMENT_REWARD = 20_000, 5_000     # награда за лайк / комментарий под постом сообщества
POST_SUFFIX = "За лайк и комментарий ты получишь награду🤫"      # автоприписка в конце каждого поста
OLD_SUFFIXES = ("За лайк и комментарий вы получите подарок!",)   # прежние приписки — заменяются на новую
REPORT_COOLDOWN, REPORT_MAX, REPORT_TTL = 60, 500, 48 * 3600  # пауза между репортами, длина, «срок жизни» активного
IMAGES_IN_CHATS = True   # слать картинки команд и в беседы (False — только в личку)
POST_MAX_AGE = 4 * 86400                                          # награда только за посты младше 4 дней
OLD_POST_MSG = "Чтобы получить награду, нужно лайкнуть/прокомментировать пост, которому меньше 4 дней"
REF_REWARD = 500_000                                              # партнёрка: суммарная награда обоим
REF_FIRST, REF_SECOND = 100_000, REF_REWARD - 100_000               # этапы: сразу / после 5 уровня приглашённого
CASINO_WIN, CASINO_WIN_VIP = 0.46, 0.48                           # шанс выигрыша в «монетке» (RTP 92% / 96%)
SLOTS_PAIR = 1.4                                                    # выплата за пару в слотах (RTP ≈ 96%)
PRESTIGE_MIN_LVL, DUEL_MIN_LVL = 25, 3                            # пороги новых механик по уровню
ACTIVE_WINDOW = 7 * 86400                                         # кто не заходил дольше — не считается бойцом клана
DONATE = f"Для покупки за реальные деньги пишите владельцу: vk.com/id{OWNER}"

log = logging.getLogger("pchelka")

# ═════════════════════════ Игровые данные ═════════════════════════
# id: (название, эмодзи, цена, доход в час)
BUSINESSES = {
    1: ("Ларёк с мёдом", "🍯", 20_000, 500),
    2: ("Кофейня", "☕", 100_000, 2_800),
    3: ("Пасека", "🐝", 450_000, 13_000),
    4: ("Супермаркет", "🛒", 1_800_000, 55_000),
    5: ("Автосалон", "🚘", 7_500_000, 240_000),
    6: ("Бизнес-центр", "🏢", 30_000_000, 1_050_000),
    7: ("IT-корпорация", "💻", 150_000_000, 5_500_000),
}
# id: (название, эмодзи, цена, бонус к доходу %, защита)
HOUSES = {
    1: ("Палатка", "⛺", 10_000, 1, 5),
    2: ("Комната в общаге", "🛏", 60_000, 3, 10),
    3: ("Студия", "🏠", 300_000, 5, 20),
    4: ("Дом в пригороде", "🏡", 1_500_000, 8, 35),
    5: ("Коттедж", "🏘", 7_000_000, 12, 60),
    6: ("Особняк", "🏰", 35_000_000, 18, 100),
    7: ("Пентхаус", "🌆", 180_000_000, 25, 170),
}
# id: (название, эмодзи, цена, боевая мощь, сокращение кулдауна работы %)
CARS = {
    1: ("Велосипед", "🚲", 5_000, 5, 0),
    2: ("Жигули", "🚙", 45_000, 15, 2),
    3: ("Kia Rio", "🚗", 250_000, 30, 4),
    4: ("Toyota Camry", "🚘", 1_200_000, 55, 6),
    5: ("BMW M5", "🏎", 5_500_000, 90, 9),
    6: ("Mercedes G63", "🚓", 28_000_000, 150, 12),
    7: ("Lamborghini", "🏎", 120_000_000, 240, 16),
    8: ("Bugatti", "🏁", 500_000_000, 400, 20),
}
CATS = {"house": ("🏠", "Дома", HOUSES, "дом"), "car": ("🚗", "Машины", CARS, "машина")}
JOBS = [(1, "Курьер"), (5, "Продавец"), (10, "Менеджер"), (20, "Руководитель"),
        (35, "Директор"), (50, "Бизнес-магнат")]
SLOTS = [("🍒", 30, 3), ("🍋", 25, 4), ("🐝", 20, 6), ("🍯", 15, 10), ("💎", 10, 25)]

# Достижения: id -> (название, условие, награда в мёде)
ACHIEVEMENTS = {
    "first_bonus": ("Первый бонус", "получить первый бонус", 1_000),
    "first_work": ("Трудоголик", "отработать первую смену", 1_000),
    "rich_100k": ("Крепкий середняк", "накопить 100 000🍯", 5_000),
    "rich_10m": ("Магнат", "накопить 10 000 000🍯", 50_000),
    "biz1": ("Предприниматель", "купить первый бизнес", 5_000),
    "biz_all": ("Империя", "владеть всеми бизнесами сразу", 100_000),
    "lvl10": ("Десятка", "достичь 10 уровня", 10_000),
    "lvl25": ("Ветеран", "достичь 25 уровня", 50_000),
    "lvl50": ("Легенда улья", "достичь 50 уровня", 250_000),
    "clan_join": ("Свой парень", "вступить в клан", 5_000),
    "clan_win": ("Полководец", "выиграть битву кланов лидером", 25_000),
    "ref1": ("Агент", "пригласить первого реферала (до 5 его уровня)", 10_000),
    "ref10": ("Сетевой магнат", "пригласить 10 рефералов", 150_000),
    "duel_win": ("Дуэлянт", "выиграть дуэль", 10_000),
    "set_full": ("Модник", "надеть полный сет одежды", 15_000),
    "like1": ("Лайкер", "получить награду за лайк поста", 2_000),
    "shop1": ("Шопоголик", "купить одежду в магазине", 5_000),
    "prestige1": ("Звезда улья", "купить первую престиж-звезду", 50_000),
    "durak_play": ("Картёжник", "сыграть партию в дурака", 2_000),
    "durak_win": ("Козырной туз", "выиграть партию в дурака", 15_000),
}
# Ежедневные задания: (id, вид для прогресса, текст, нужно сделать, награда)
QUEST_POOL = [
    ("work1", "work", "Отработать 1 смену", 1, 1_000),
    ("work3", "work", "Отработать 3 смены", 3, 2_500),
    ("collect1", "collect", "Собрать выручку с бизнеса", 1, 1_500),
    ("collect3", "collect", "Собрать выручку с бизнеса 3 раза", 3, 4_000),
    ("casino2", "casino", "Сыграть в казино 2 раза", 2, 2_000),
    ("slots2", "slots", "Крутить слоты 2 раза", 2, 2_000),
    ("pay1", "pay", "Сделать перевод другому игроку", 1, 2_000),
    ("buy1", "buy", "Что-нибудь купить", 1, 2_500),
    ("like1", "like", "Получить награду за лайк поста сообщества", 1, 3_000),
    ("comment1", "comment", "Получить награду за комментарий", 1, 1_500),
    ("wear1", "wear", "Надеть вещь из гардероба", 1, 1_500),
    ("clan1", "clan_donate", "Внести взнос в казну клана", 1, 3_000),
    ("duel1", "duel", "Участвовать в дуэли", 1, 3_000),
    ("duelwin1", "duel_win", "Выиграть дуэль", 1, 5_000),
    ("durak1", "durak", "Сыграть партию в дурака", 1, 3_000),
    ("durakwin1", "durak_win", "Выиграть партию в дурака", 1, 5_000),
]
QUEST_BY_ID = {q[0]: q for q in QUEST_POOL}
LEVEL_UNLOCKS = [(3, "⚔️ дуэли — /дуэль"), (5, "🤝 второй этап партнёрки (+400 000🍯)"),
                 (10, "🏅 достижение «Десятка»"), (25, "⭐ престиж-звёзды — /престиж"),
                 (50, "👑 достижение «Легенда улья»")]

# Права админских ролей (владелец = ADMIN_ID имеет всё и управляет ролями)
PERMS = {
    "ban": "бан и разбан", "kick": "кик из бесед", "mute": "мут и размут",
    "givevip": "выдача и снятие VIP", "givemoney": "выдача и снятие денег",
    "stats": "статистика и список бесед", "broadcast": "рассылка в беседы",
    "log": "журнал действий", "reports": "репорты игроков (получать, принимать, отвечать)",
    "clothes": "одежда: создание, выдача, сеты, магазин",
}
DEFAULT_ROLES = {"moderator": "kick,mute", "admin": "kick,mute,ban,givevip"}

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT DEFAULT '',
       money INTEGER DEFAULT 5000, xp INTEGER DEFAULT 0, vip_until INTEGER DEFAULT 0,
       ban_until INTEGER DEFAULT 0, ban_reason TEXT DEFAULT '', mute_until INTEGER DEFAULT 0,
       mute_reason TEXT DEFAULT '', last_bonus INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
       last_work INTEGER DEFAULT 0, clan_id INTEGER DEFAULT 0, created INTEGER DEFAULT 0, ref_code TEXT, ref_by INTEGER DEFAULT 0,
       refs INTEGER DEFAULT 0, started INTEGER DEFAULT 0,
       prestige INTEGER DEFAULT 0, ref_paid INTEGER DEFAULT 0, notify INTEGER DEFAULT 0,
       last_seen INTEGER DEFAULT 0, last_duel INTEGER DEFAULT 0,
       jail_until INTEGER DEFAULT 0, jail_reason TEXT DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS clans(id INTEGER PRIMARY KEY AUTOINCREMENT,
       name TEXT, key TEXT UNIQUE, leader INTEGER, money INTEGER DEFAULT 0,
       lvl INTEGER DEFAULT 1, rating INTEGER DEFAULT 1000, wins INTEGER DEFAULT 0,
       losses INTEGER DEFAULT 0, last_battle INTEGER DEFAULT 0, shield_until INTEGER DEFAULT 0,
       created INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS biz(user_id INTEGER, biz_id INTEGER, lvl INTEGER DEFAULT 1,
       last_collect INTEGER, PRIMARY KEY(user_id, biz_id))""",
    """CREATE TABLE IF NOT EXISTS assets(user_id INTEGER, kind TEXT, item_id INTEGER,
       PRIMARY KEY(user_id, kind, item_id))""",
    """CREATE TABLE IF NOT EXISTS rewards(user_id INTEGER, kind TEXT, post_id INTEGER, ts INTEGER,
       PRIMARY KEY(user_id, kind, post_id))""",
    """CREATE TABLE IF NOT EXISTS pch_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT,
       ts INTEGER, status TEXT DEFAULT 'open', admin INTEGER DEFAULT 0, taken_ts INTEGER DEFAULT 0,
       answer TEXT, closed_ts INTEGER DEFAULT 0)""",
    "CREATE TABLE IF NOT EXISTS pch_report_msgs(report_id INTEGER, peer_id INTEGER, msg_id INTEGER, PRIMARY KEY(report_id, peer_id))",
    """CREATE TABLE IF NOT EXISTS pch_clothes(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, key TEXT UNIQUE,
       type TEXT, ts INTEGER)""",
    "CREATE TABLE IF NOT EXISTS pch_inventory(user_id INTEGER, item_id INTEGER, ts INTEGER, PRIMARY KEY(user_id, item_id))",
    "CREATE INDEX IF NOT EXISTS idx_pch_inv_item ON pch_inventory(item_id)",
    "CREATE TABLE IF NOT EXISTS pch_worn(user_id INTEGER, type TEXT, item_id INTEGER, PRIMARY KEY(user_id, type))",
    "CREATE TABLE IF NOT EXISTS pch_sets(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, key TEXT UNIQUE, ts INTEGER)",
    "CREATE TABLE IF NOT EXISTS pch_set_items(set_id INTEGER, item_id INTEGER, PRIMARY KEY(set_id, item_id))",
    """CREATE TABLE IF NOT EXISTS pch_shop(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref INTEGER, price INTEGER,
       stock INTEGER DEFAULT 0, unlimited INTEGER DEFAULT 1, sold INTEGER DEFAULT 0, ts INTEGER, UNIQUE(kind, ref))""",
    "CREATE TABLE IF NOT EXISTS pch_media(key TEXT PRIMARY KEY, att TEXT, sig TEXT)",
    "CREATE TABLE IF NOT EXISTS pch_meta(key TEXT PRIMARY KEY, value TEXT DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS roles(name TEXT PRIMARY KEY, perms TEXT DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY, role TEXT)",
    "CREATE TABLE IF NOT EXISTS chats(peer_id INTEGER PRIMARY KEY, title TEXT DEFAULT '', seen INTEGER DEFAULT 0)",
    """CREATE TABLE IF NOT EXISTS alog(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER,
       admin INTEGER, action TEXT, target INTEGER, info TEXT)""",
    """CREATE TABLE IF NOT EXISTS pch_ledger(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
       ts INTEGER, delta INTEGER, reason TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_pch_ledger_user ON pch_ledger(user_id,ts)",
    "CREATE TABLE IF NOT EXISTS pch_ach(user_id INTEGER, ach_id TEXT, ts INTEGER, PRIMARY KEY(user_id,ach_id))",
    """CREATE TABLE IF NOT EXISTS pch_quests(user_id INTEGER, day TEXT, quest_id TEXT, kind TEXT,
       need INTEGER, progress INTEGER DEFAULT 0, claimed INTEGER DEFAULT 0,
       PRIMARY KEY(user_id,day,quest_id))""",
    """CREATE TABLE IF NOT EXISTS pch_duels(id INTEGER PRIMARY KEY AUTOINCREMENT, challenger INTEGER,
       opponent INTEGER, stake INTEGER, status TEXT DEFAULT 'open', winner INTEGER DEFAULT 0, ts INTEGER)""",
    """CREATE TABLE IF NOT EXISTS pch_durak_rooms(id INTEGER PRIMARY KEY AUTOINCREMENT, creator INTEGER,
       peer_id INTEGER, title TEXT DEFAULT '', stake INTEGER, password TEXT DEFAULT '',
       max_players INTEGER DEFAULT 4, status TEXT DEFAULT 'waiting', created INTEGER, updated INTEGER)""",
    """CREATE TABLE IF NOT EXISTS pch_durak_players(room_id INTEGER, user_id INTEGER, seat INTEGER,
       joined INTEGER, PRIMARY KEY(room_id,user_id))""",
    """CREATE INDEX IF NOT EXISTS idx_durak_players_user ON pch_durak_players(user_id)""",
    """CREATE TABLE IF NOT EXISTS pch_durak_games(room_id INTEGER PRIMARY KEY, state TEXT,
       turn_until INTEGER DEFAULT 0, updated INTEGER)""",
    """CREATE TABLE IF NOT EXISTS pch_seasons(id INTEGER PRIMARY KEY,
       started_by INTEGER DEFAULT 0, started_at INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS pch_factions(id INTEGER PRIMARY KEY AUTOINCREMENT,
       name TEXT, direction TEXT, leader_id INTEGER DEFAULT 0, created INTEGER DEFAULT 0, updated INTEGER DEFAULT 0,
       money INTEGER DEFAULT 0, tax_rate INTEGER DEFAULT 0, tax_last INTEGER DEFAULT 0, decree_count INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS pch_decrees(faction_id INTEGER, num INTEGER, text TEXT DEFAULT '',
       author_id INTEGER DEFAULT 0, author_name TEXT DEFAULT '', ts INTEGER DEFAULT 0, repealed INTEGER DEFAULT 0,
       PRIMARY KEY(faction_id,num))""",
    "CREATE INDEX IF NOT EXISTS idx_decrees_faction_num ON pch_decrees(faction_id,num)",
    """CREATE TABLE IF NOT EXISTS pch_faction_members(user_id INTEGER PRIMARY KEY, faction_id INTEGER,
       rank INTEGER DEFAULT 0, joined INTEGER DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_fac_members_faction ON pch_faction_members(faction_id,rank)",
    """CREATE TABLE IF NOT EXISTS pch_faction_invites(id INTEGER PRIMARY KEY AUTOINCREMENT, faction_id INTEGER,
       user_id INTEGER, inviter INTEGER DEFAULT 0, status TEXT DEFAULT 'pending', ts INTEGER DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_fac_invites_user ON pch_faction_invites(user_id,status)",
    """CREATE TABLE IF NOT EXISTS pch_faction_rank_perms(faction_id INTEGER, rank INTEGER, perm TEXT,
       allowed INTEGER DEFAULT 1, PRIMARY KEY(faction_id,rank,perm))""",
    """CREATE TABLE IF NOT EXISTS pch_wanted(user_id INTEGER PRIMARY KEY, stars INTEGER DEFAULT 0, reason TEXT DEFAULT '',
       issuer INTEGER DEFAULT 0, faction_id INTEGER DEFAULT 0, ts INTEGER DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_wanted_stars ON pch_wanted(stars)",
    """CREATE TABLE IF NOT EXISTS pch_arrests(id INTEGER PRIMARY KEY AUTOINCREMENT, cop_id INTEGER, target_id INTEGER,
       faction_id INTEGER, peer_id INTEGER, msg_id INTEGER DEFAULT 0, status TEXT DEFAULT 'cop_turn',
       cop_action TEXT DEFAULT '', suspect_action TEXT DEFAULT '', stars INTEGER DEFAULT 0, sentence_min INTEGER DEFAULT 0,
       reason TEXT DEFAULT '', final_text TEXT DEFAULT '', created INTEGER DEFAULT 0, expires INTEGER DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS idx_arrests_status ON pch_arrests(status,expires)",
]


# ═════════════════════════ Утилиты ═════════════════════════
def now():
    return int(time.time())


def fm(n):
    return f"{int(n):,}".replace(",", " ") + CUR


def lvl_of(xp):
    return int((xp / 60) ** 0.5) + 1


def need_xp(lvl):
    return 60 * lvl * lvl


def fdur(s):
    s = int(max(s, 0))
    if s < 60:
        return f"{s}с"
    s = (s + 59) // 60 * 60
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return " ".join(p for p in (f"{d}д" if d else "", f"{h}ч" if h else "", f"{m}м" if m else "") if p)


def fd(dur):
    return "навсегда" if dur < 0 else fdur(dur)


def funtil(ts):
    return "навсегда" if ts >= PERM_TS else fdur(ts - now())


def until_ts(dur):
    return PERM_TS if dur < 0 else now() + dur


def dt(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.gmtime(ts + 3 * 3600))  # МСК


def today_str(ts=None):
    return time.strftime("%Y-%m-%d", time.gmtime((ts or now()) + 3 * 3600))  # МСК


def is_weekend(ts=None):
    return time.gmtime((ts or now()) + 3 * 3600).tm_wday >= 5  # сб/вс по МСК


def event_mult():
    """В выходные доход от бонуса, работы и бизнесов удваивается."""
    return 2.0 if is_weekend() else 1.0


def job_of(lv):
    """(название должности, индекс ступени) по уровню."""
    idx = max(i for i, (l, _) in enumerate(JOBS) if l <= lv)
    return JOBS[idx][1], idx


UNITS = {"s": 1, "с": 1, "m": 60, "м": 60, "h": 3600, "ч": 3600,
         "d": 86400, "д": 86400, "w": 604800, "н": 604800}


def parse_dur(s):
    """'30m' / '2h' / '30d' / 'perm' → секунды; -1 = навсегда; None = не срок."""
    s = s.lower()
    if s in ("perm", "навсегда", "forever", "inf"):
        return -1
    m = re.fullmatch(r"(\d+)(мин|min|sec|[smhdwсмчдн])", s)
    return int(m[1]) * UNITS[m[2][0]] if m else None


def parse_amount(s, have=0):
    s = s.lower().replace(" ", "").replace("_", "")
    if s in ("все", "всё", "all"):
        return have if have > 0 else None
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)([кk]{0,3})", s)
    if not m:
        return None
    n = int(float(m[1].replace(",", ".")) * 1000 ** len(m[2]))
    return n if 0 < n <= 10 ** 12 else None


def ln(u):
    return f"[id{u['id']}|{u['name'] or 'id' + str(u['id'])}]"


def vip(u):
    return u["vip_until"] > now()


def mult(u, ass):
    pct = min(100, sum(HOUSES[i][3] for k, i in ass if k == "house")) + (25 if vip(u) else 0)
    prestige = u.get("prestige", 0) if isinstance(u, dict) else 0
    return (1 + pct / 100) * (1 + 0.1 * prestige)  # каждая престиж-звезда: +10% ко всему доходу


def power(u, ass):
    prestige = u.get("prestige", 0) if isinstance(u, dict) else 0
    p = lvl_of(u["xp"]) * 10 + (50 if vip(u) else 0) + 5 * prestige
    return p + sum(CARS[i][3] if k == "car" else HOUSES[i][4] for k, i in ass)


def cdcut(ass):
    return min(40, sum(CARS[i][4] for k, i in ass if k == "car"))


def biz_inc(bid, lvl):
    return int(BUSINESSES[bid][3] * (1 + 0.6 * (lvl - 1)))


def lvlup(u, gain):
    a, b = lvl_of(u["xp"]), lvl_of(u["xp"] + gain)
    return f"\n🎉 Новый уровень: {b}!" if b > a else ""


def msg_id(resp):
    """id отправленного сообщения из ответа messages.send (число, список или словарь)."""
    if isinstance(resp, bool):
        return 0
    if isinstance(resp, int):
        return resp
    if isinstance(resp, list) and resp:
        resp = resp[0]
    return (resp.get("message_id") or 0) if isinstance(resp, dict) else 0


def take_kb(rid):
    """Инлайн-кнопка «Принять» под репортом (callback-кнопка)."""
    return json.dumps({"inline": True, "buttons": [[{"action": {
        "type": "callback", "label": "✅ Принять", "payload": json.dumps({"cmd": "take", "id": rid})},
        "color": "positive"}]]}, ensure_ascii=False)


def suffixed(text):
    """Текст поста с припиской в конце; None — приписка уже стоит."""
    t = (text or "").rstrip()
    if POST_SUFFIX in t:
        return None
    for old in OLD_SUFFIXES:
        if t.endswith(old):
            t = t[:-len(old)].rstrip()
    return f"{t}\n\n{POST_SUFFIX}" if t else POST_SUFFIX


def post_author_ok(o):
    """Пост сообщества, который можно дополнить: от имени группы, владельца или с подписью админа.
    Случайные посты посетителей на стене не трогаем."""
    if o.get("owner_id") != -VK_ID:
        return False
    return o.get("from_id") in (-VK_ID, OWNER) or bool(o.get("signer_id"))


def build_att(post):
    """Вложения поста в формате wall.edit; None — если какое-то вложение не удаётся воспроизвести."""
    out = []
    for a in post.get("attachments") or []:
        x = a.get(a.get("type")) or {}
        if a.get("type") == "link" and x.get("url"):
            out.append(x["url"])
        elif x.get("id") is not None and x.get("owner_id") is not None:
            out.append(f"{a['type']}{x['owner_id']}_{x['id']}" + (f"_{x['access_key']}" if x.get("access_key") else ""))
        elif a.get("id") is not None and a.get("owner_id") is not None:
            out.append(f"{a['type']}{a['owner_id']}_{a['id']}" + (f"_{a['access_key']}" if a.get("access_key") else ""))
        else:
            return None
    return out


def kb(rows):
    return json.dumps({"one_time": False, "inline": False, "buttons": [
        [{"action": {"type": "text", "label": l}, "color": c} for l, c in row] for row in rows]},
        ensure_ascii=False)


def ikb(rows):
    """Инлайн-клавиатура из callback-кнопок. rows: [[(подпись, payload-dict, цвет), …], …]."""
    return json.dumps({"inline": True, "buttons": [
        [{"action": {"type": "callback", "label": l,
                     "payload": json.dumps(pl, ensure_ascii=False)}, "color": c} for l, pl, c in row]
        for row in rows]}, ensure_ascii=False)


MAIN_KB = kb([[("Профиль", "primary"), ("Бонус", "positive"), ("Работа", "positive")],
              [("Бизнес", "secondary"), ("Дом", "secondary"), ("Машина", "secondary")],
              [("Клан", "secondary"), ("Топ", "secondary"), ("Помощь", "secondary")],
              [("Партнёрка", "primary"), ("Магазин", "primary"), ("Гардероб", "secondary")],
              [("Задания", "primary"), ("Казино", "primary"), ("Дуэль", "secondary")]])

HELP = """🐝 ПЧЕЛКА · РП-экономика ВКонтакте
━━━━━━━━━━━━━━
👤 /профиль [@user] · /баланс · /топ [уровень|кланы|неделя]
💰 /бонус — ежедневный подарок · /работа — смена
🎰 /казино — меню (монетка, слоты, дурак) · ставки от 100🍯 без максимума · /слоты <ставка>
💸 /перевод @user <сумма> · /история — куда уходит мёд
🏢 /бизнес — пассивный доход
🏠 /дом · 🚗 /машина — имущество: бонусы и мощь
🏴 /клан — кланы, казна и битвы кланов
🛡 /фракция — ваша фракция · 📜 /gov, /указ и /указы — гос.новости и указы · 📰 /новость — новости · 🚔 /wanted — планшет розыска
⚔️ /дуэль @user <ставка> — личный бой (с 3 уровня)
⭐ /вип — привилегии · /престиж — звезда за эндгейм-мёд (с 25 уровня)
🗓 /сезон — текущий сезон · /сезон инфо — подробно о сезоне
━━━━━━━━━━━━━━
🎁 Лайк на пост сообщества — +20 000🍯, комментарий — +5 000🍯 (посты младше 4 дней, раз на пост)
🤝 /партнёрка — 100 000🍯 обоим сразу и ещё 400 000🍯, когда друг дойдёт до 5 уровня
📨 /репорт «текст» — вопрос или жалоба админам
👕 /магазин · /гардероб — одежда: покупай и надевай (полный сет = +10% к доходу)
📋 /задания — ежедневные задания · 🏆 /достижения · 🔔 /напоминания вкл — уведомления о бонусе
🌅 В выходные бонус, работа и бизнес платят ×2
💡 Суммы: 5к = 5 000 · 2кк = 2 000 000 · «все» = весь баланс
🐣 Новичкам: /бонус → /работа → велосипед за стартовые 5 000🍯 → /бизнес купить 1"""

GREET = ("🐝 Пчелка на связи!\nВыдайте мне права администратора беседы — тогда заработают "
         "модерация (кик, мут) и защита от забаненных.\nКоманды: /помощь")

WELCOME = ("🐝 Добро пожаловать в «Пчёлку»! Ваши стартовые 5 000🍯 уже на балансе.\n"
           "Первые шаги:\n1️⃣ /бонус — подарок\n2️⃣ /работа — заработать ещё\n"
           "3️⃣ /машина купить 1 — велосипед за 5 000🍯\n4️⃣ /бизнес купить 1 — лаёк с мёдом\n"
           "Полный список команд: /помощь")


# ═════════════════════════ База данных (Turso HTTP) ═════════════════════════
class Res:
    def __init__(s, rows, n, last):
        s.rows, s.n, s.last = rows, n, last


class DB:
    def __init__(s, url, token, http):
        s.url = url.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"
        s.h, s.http = {"Authorization": f"Bearer {token}"}, http

    @staticmethod
    def enc(v):
        if v is None:
            return {"type": "null"}
        if isinstance(v, (bool, int)):
            return {"type": "integer", "value": str(int(v))}
        if isinstance(v, float):
            return {"type": "float", "value": v}
        return {"type": "text", "value": str(v)}

    @staticmethod
    def dec(c):
        t, v = c["type"], c.get("value")
        return None if t == "null" else int(v) if t == "integer" else float(v) if t == "float" else v

    async def run(s, sql, args=()):
        body = {"requests": [{"type": "execute", "stmt": {"sql": sql, "args": [s.enc(a) for a in args]}},
                             {"type": "close"}]}
        for i in range(3):
            try:
                async with s.http.post(s.url, json=body, headers=s.h) as r:
                    d = await r.json(content_type=None)
                break
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if i == 2:
                    raise
                await asyncio.sleep(1 + i)
        if "results" not in d:
            raise RuntimeError(f"Turso: {d}")
        res = d["results"][0]
        if res["type"] != "ok":
            raise RuntimeError(res.get("error", {}).get("message", str(res)))
        r = res["response"]["result"]
        cols = [c["name"] for c in r["cols"]]
        rows = [dict(zip(cols, map(s.dec, row))) for row in r["rows"]]
        return Res(rows, r.get("affected_row_count", 0), int(r.get("last_insert_rowid") or 0))

    async def q(s, sql, a=()):
        return (await s.run(sql, a)).rows

    async def q1(s, sql, a=()):
        r = await s.q(sql, a)
        return r[0] if r else None

    async def x(s, sql, a=()):
        return (await s.run(sql, a)).n


# ═════════════════════════ Ядро бота ═════════════════════════
COMMANDS = {}


def command(*names):
    def deco(f):
        for n in names:
            COMMANDS[n] = f
        return f
    return deco


class VKError(Exception):
    def __init__(s, code, msg):
        super().__init__(f"VK {code}: {msg}")
        s.code = code


class Ctx:
    def __init__(s, b, m, cmd, raw):
        s.b, s.m, s.cmd, s.raw, s.args = b, m, cmd, raw, raw.split()
        s.uid, s.peer = m["from_id"], m["peer_id"]
        s.chat = s.peer > 2_000_000_000
        s.u = None

    async def reply(s, text, img=None, ikb=None, img_data=None):
        await s.b.send(s.peer, text, img, ikb=ikb, img_data=img_data)


MENT = re.compile(r"\[id(\d+)\|[^\]]*\]")
LINK = re.compile(r"(?:(?:https?://)?(?:m\.)?vk\.(?:com|ru)/|@|\*)([\w.]+)")


class Bot:
    def __init__(s, http):
        s.http, s.db = http, DB(DB_URL, DB_TOKEN, http)
        s.roles, s.admins, s.chats = {}, {}, set()
        s.locks, s.last, s.tasks, s.t0 = defaultdict(asyncio.Lock), {}, set(), time.time()
        s.ready, s.seen = asyncio.Event(), {}
        s.pdates, s.warned, s.fixing = {}, set(), False
        s.media, s.media_off, s.up_lock, s.photo_err = {}, 0.0, asyncio.Lock(), ""
        s.dyn_media = {}
        s.granting = False
        s.notified, s.pending_broadcast = set(), {}
        s.durak_locks = defaultdict(asyncio.Lock)
        s.season_lock = asyncio.Lock()
        s.faction_lock = asyncio.Lock()

    # ── VK API ──
    async def vk(s, method, **p):
        p.update(access_token=VK_TOKEN, v=API_V)
        for i in range(3):
            async with s.http.post(f"https://api.vk.com/method/{method}", data=p) as r:
                d = await r.json(content_type=None)
            e = d.get("error")
            if e and e.get("error_code") in (6, 9) and i < 2:
                await asyncio.sleep(0.5 * (i + 1))
                continue
            break
        if "error" in d:
            raise VKError(d["error"]["error_code"], d["error"]["error_msg"])
        return d["response"]

    async def photo(s, key):
        """attachment картинки команды. В ВК загружается один раз, дальше берётся из кэша и БД."""
        data = load_image(key)
        if not data or time.time() < s.media_off:
            return None
        sig = hashlib.md5(data).hexdigest()[:10]
        hit = s.media.get(key)
        if hit and hit[1] == sig:
            return hit[0]
        async with s.up_lock:
            hit = s.media.get(key)
            if hit and hit[1] == sig:
                return hit[0]
            row = await s.db.q1("SELECT att,sig FROM pch_media WHERE key=?", (key,))
            if row and row["sig"] == sig:
                s.media[key] = (row["att"], sig)
                return row["att"]
            try:
                srv = await s.vk("photos.getMessagesUploadServer")
                form = aiohttp.FormData()
                form.add_field("photo", data, filename=f"{key}.jpg", content_type="image/jpeg")
                async with s.http.post(srv["upload_url"], data=form) as r:
                    up = await r.json(content_type=None)
                ph = (await s.vk("photos.saveMessagesPhoto", photo=up["photo"], server=up["server"], hash=up["hash"]))[0]
                att = f"photo{ph['owner_id']}_{ph['id']}" + (f"_{ph['access_key']}" if ph.get("access_key") else "")
            except Exception as e:
                s.media_off, s.photo_err = time.time() + 600, f"{type(e).__name__}: {e}"
                log.warning("картинка %s не загрузилась (%s). 10 минут шлём без фото. Проверьте, что у токена "
                            "сообщества есть право «Фотографии»", key, e)
                return None
            s.media[key] = (att, sig)
            await s.db.x("INSERT OR REPLACE INTO pch_media(key,att,sig) VALUES(?,?,?)", (key, att, sig))
            return att

    async def photo_bytes(s, data, filename="durak.jpg", force=False):
        """Загружает свежую сгенерированную картинку (для «Дурака» — каждый ход новый снимок стола).

        Картинка кэшируется по хэшу байтов: один и тот же снимок стола не перезаливается
        для каждого получателя. Ошибка загрузки НЕ отключает фото на 10 минут (раньше один
        сбой ВК — и за всю партию снимков больше не было): пробуем до 3 раз с новым сервером
        загрузки, а на следующем ходе — снова.
        """
        if not data:
            return None
        dyn = getattr(s, "dyn_media", None)
        if dyn is None:
            dyn = s.dyn_media = {}
        sig = hashlib.md5(data).hexdigest()
        if not force and sig in dyn:
            return dyn[sig]
        async with s.up_lock:
            if not force and sig in dyn:
                return dyn[sig]
            for attempt in range(3):
                try:
                    srv = await s.vk("photos.getMessagesUploadServer")
                    form = aiohttp.FormData()
                    form.add_field("photo", data, filename=filename, content_type="image/jpeg")
                    async with s.http.post(srv["upload_url"], data=form) as r:
                        up = await r.json(content_type=None)
                    if not up or "photo" not in up or "server" not in up or "hash" not in up:
                        raise RuntimeError(f"странный ответ сервера загрузки: {str(up)[:200]}")
                    ph = (await s.vk("photos.saveMessagesPhoto", photo=up["photo"], server=up["server"], hash=up["hash"]))[0]
                    att = f"photo{ph['owner_id']}_{ph['id']}" + (f"_{ph['access_key']}" if ph.get("access_key") else "")
                    if len(dyn) > 100:
                        dyn.clear()
                    dyn[sig] = att
                    s.photo_err = ""
                    return att
                except Exception as e:
                    s.photo_err = f"{type(e).__name__}: {e}"
                    log.warning("динамическая картинка: попытка %s не удалась (%s)", attempt + 1, e)
                    await asyncio.sleep(0.4 * (attempt + 1))
            return None

    async def send(s, peer, text, img=None, kb=None, ikb=None, img_data=None):
        p = dict(peer_id=peer, message=text[:4000], random_id=random.getrandbits(31), disable_mentions=1)
        if ikb:
            p["keyboard"] = ikb
        elif kb:
            p["keyboard"] = kb
        elif peer < 2_000_000_000:
            p["keyboard"] = MAIN_KB
        if img_data:
            att = await s.photo_bytes(img_data)
            if att:
                p["attachment"] = att
        elif img and (peer < 2_000_000_000 or IMAGES_IN_CHATS):
            att = await s.photo(img)
            if att:
                p["attachment"] = att
        dyn_retry = False
        for _ in range(3):
            try:
                return await s.vk("messages.send", **p)
            except VKError as e:
                if e.code == 912 and "keyboard" in p:     # «Возможности ботов» выключены — без клавиатуры
                    p.pop("keyboard")
                elif e.code in (7, 900, 901, 902):         # писать этому пользователю нельзя — повтор бесполезен
                    log.warning("send %s: %s", peer, e)
                    return
                elif "attachment" in p:                    # фото не принято
                    if img_data and not dyn_retry:         # динамическое фото: перезаливаем свежую копию и повторяем с ней
                        dyn_retry = True
                        fresh = await s.photo_bytes(img_data, force=True)
                        log.warning("send %s: фото не принято (%s), перезалил (%s) и повторяю с новым вложением", peer, e, bool(fresh))
                        if fresh:
                            p["attachment"] = fresh
                            p["random_id"] = random.getrandbits(31)
                            continue
                    p.pop("attachment")                    # не помогло — шлём текст без него
                    log.warning("send %s: фото %s не принято (%s)", peer, img, e)
                    if e.code == 100 and img:              # вложение недействительно — перезагрузим в следующий раз
                        s.media.pop(img, None)
                        try:
                            await s.db.x("DELETE FROM pch_media WHERE key=?", (img,))
                        except Exception:
                            pass
                else:
                    log.warning("send %s: %s", peer, e)
                    return
                p["random_id"] = random.getrandbits(31)
            except Exception as e:
                log.warning("send %s: %s", peer, e)
                return
        log.warning("send %s: не удалось отправить", peer)

    async def kick(s, peer, uid):
        """0 — успех, иначе код ошибки VK (15 — нет прав, 935 — нет в беседе)."""
        try:
            await s.vk("messages.removeChatUser", chat_id=peer - 2_000_000_000, member_id=uid)
            return 0
        except VKError as e:
            return e.code
        except Exception:
            return -1

    async def kick_everywhere(s, uid):
        n = 0
        for peer in sorted(s.chats)[:100]:
            n += await s.kick(peer, uid) == 0
            await asyncio.sleep(0.06)
        return n

    # ── Запуск ──
    async def setup(s):
        for q in SCHEMA:
            await s.db.x(q)
        for col, ddl in (("ref_code", "TEXT"), ("ref_by", "INTEGER DEFAULT 0"),
                         ("refs", "INTEGER DEFAULT 0"), ("started", "INTEGER DEFAULT 0"),
                         ("prestige", "INTEGER DEFAULT 0"), ("ref_paid", "INTEGER DEFAULT 0"),
                         ("notify", "INTEGER DEFAULT 0"), ("last_seen", "INTEGER DEFAULT 0"),
                         ("last_duel", "INTEGER DEFAULT 0"), ("jail_until", "INTEGER DEFAULT 0"), ("jail_reason", "TEXT DEFAULT ''")):
            try:  # миграция старой базы; на свежей колонка уже есть — ошибка игнорируется
                await s.db.x(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
                if col == "started":  # все, кто уже играл, считаются зарегистрированными
                    await s.db.x("UPDATE users SET started=1")
                elif col == "ref_paid":  # старые рефералы уже получили все 500 000 целиком
                    await s.db.x("UPDATE users SET ref_paid=1 WHERE ref_by!=0")
                elif col == "last_seen":  # не наказываем старые кланы мгновенно
                    await s.db.x("UPDATE users SET last_seen=? WHERE started=1", (now(),))
            except Exception:
                pass
        await s.db.x("CREATE UNIQUE INDEX IF NOT EXISTS idx_ref_code ON users(ref_code)")
        for col, ddl in (("money", "INTEGER DEFAULT 0"), ("tax_rate", "INTEGER DEFAULT 0"),
                         ("tax_last", "INTEGER DEFAULT 0"), ("decree_count", "INTEGER DEFAULT 0")):
            try:  # миграция старой базы фракций
                await s.db.x(f"ALTER TABLE pch_factions ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        if not await s.db.q1("SELECT 1 AS x FROM roles"):
            for n, p in DEFAULT_ROLES.items():
                await s.db.x("INSERT INTO roles(name,perms) VALUES(?,?)", (n, p))
        await s.reload_roles()
        s.chats = {r["peer_id"] for r in await s.db.q("SELECT peer_id FROM chats")}
        try:
            await s.db.x("ALTER TABLE pch_decrees ADD COLUMN repealed INTEGER DEFAULT 0")
        except Exception:
            pass
        try:
            await s.backfill_decrees()
        except Exception:
            pass
        try:
            if not await s.db.q1("SELECT value FROM pch_meta WHERE key='decree_history_v1'"):
                s.spawn(s.restore_decrees_history())
        except Exception:
            pass
        try:
            if not s.fixing and not await s.db.q1("SELECT value FROM pch_meta WHERE key='post_suffix_v1'"):
                s.fixing = True
                s.spawn(s.fix_all(0, OWNER, mark_key="post_suffix_v1"))
        except Exception:
            pass
        s.ready.set()
        log.info("Пчелка запущена: бесед %d, админов %d", len(s.chats), len(s.admins))

    async def reload_roles(s):
        s.roles = {r["name"]: set(filter(None, r["perms"].split(","))) for r in await s.db.q("SELECT * FROM roles")}
        s.admins = {r["user_id"]: r["role"] for r in await s.db.q("SELECT * FROM admins")}

    async def backfill_decrees(s):
        """Архив указов: для уже изданных указов заводим записи в pch_decrees. Полный текст
        в базу раньше не писался (только счётчик decree_count и фото в чаты), поэтому
        восстанавливаем доступное: начало текста (80 символов) и автора — из журнала alog,
        для остальных номеров остаётся заглушка (пустой text), текст можно вернуть
        командой /указ восстановить <номер> <текст>."""
        facs = await s.db.q("SELECT id,decree_count FROM pch_factions WHERE COALESCE(decree_count,0)>0")
        for fac in facs:
            cnt = int(fac["decree_count"] or 0)
            if cnt <= 0:
                continue
            have = {int(r["num"]) for r in await s.db.q("SELECT num FROM pch_decrees WHERE faction_id=?", (fac["id"],))}
            logs = {}
            for r in await s.db.q("SELECT admin,info,ts FROM alog WHERE action='decree' AND target=? ORDER BY ts", (fac["id"],)):
                m = re.match(r"указ №(\d+):\s?(.*)$", r.get("info") or "", re.S)
                if m:
                    logs[int(m.group(1))] = (r.get("admin") or 0, (m.group(2) or "").strip(), r.get("ts") or 0)
            for num in range(1, cnt + 1):
                if num in have:
                    continue
                author_id, text, ts = logs.get(num, (0, "", 0))
                author_name = ""
                if author_id:
                    u = await s.db.q1("SELECT name FROM users WHERE id=?", (author_id,))
                    author_name = (u or {}).get("name") or ""
                if len(text) >= 80:
                    text = text.rstrip() + "…"  # в журнале сохранилось только начало текста
                await s.db.x("INSERT OR IGNORE INTO pch_decrees(faction_id,num,text,author_id,author_name,ts) VALUES(?,?,?,?,?,?)",
                             (fac["id"], num, text, author_id, author_name, ts))

    async def restore_decrees_history(s):
        """Полные тексты старых указов из истории бесед. Раньше текст указа писался только
        в сообщение с фото во все чаты (и в журнал — первые 80 символов), в базу — нет.
        Ищем ботовские сообщения «📜 УКАЗ №N · [фракция] текст — автор» в истории бесед
        и догружаем в архив то, что длиннее уже сохранённого. Метка в pch_meta ставится
        только после полного обхода без ошибок; перезапуск — командой /архивуказов."""
        peers = [r["peer_id"] for r in await s.db.q("SELECT peer_id FROM chats WHERE peer_id>=2000000000 ORDER BY peer_id")]
        facs = await s.db.q("SELECT * FROM pch_factions WHERE direction='gov'")
        by_name = {(f["name"] or "").strip().lower(): f for f in facs}
        seen = updated = errors = 0
        for peer in peers:
            offset = 0
            while offset <= 2000:
                try:
                    r = await s.vk("messages.getHistory", peer_id=peer, count=200, offset=offset)
                except Exception:
                    errors += 1
                    break
                items = (r or {}).get("items") or []
                if not items:
                    break
                for m in items:
                    if abs(int(m.get("from_id") or 0)) != VK_ID:
                        continue
                    mm = re.match(r"📜 УКАЗ №(\d+) · \[(.*?)\]\s*\n(.*)", m.get("text") or "", re.S)
                    if not mm:
                        continue
                    seen += 1
                    num = int(mm.group(1))
                    fname = mm.group(2).strip()
                    body = mm.group(3).strip()
                    sender = ""
                    sm = re.match(r"^(.*?)\n— ([^\n]+)$", body, re.S)
                    if sm:
                        body, sender = sm.group(1).strip(), sm.group(2).strip()
                    fac = by_name.get(fname.lower())
                    if not fac and len(facs) == 1:
                        fac = facs[0]
                    if not fac:
                        continue
                    ts = int(m.get("date") or 0)
                    row = await s.db.q1("SELECT * FROM pch_decrees WHERE faction_id=? AND num=?", (fac["id"], num))
                    if not row:
                        await s.db.x("INSERT OR IGNORE INTO pch_decrees(faction_id,num,text,author_id,author_name,ts) VALUES(?,?,?,?,?,?)",
                                     (fac["id"], num, body, 0, sender, ts))
                        updated += 1
                    elif len(body) > len(row.get("text") or ""):
                        await s.db.x("UPDATE pch_decrees SET text=?, author_name=COALESCE(NULLIF(author_name,''),?), "
                                     "ts=CASE WHEN COALESCE(ts,0)=0 THEN ? ELSE ts END WHERE faction_id=? AND num=?",
                                     (body, sender, ts, fac["id"], num))
                        updated += 1
                if len(items) < 200:
                    break
                offset += 200
                await asyncio.sleep(0.15)
        log.info("архив указов: история бесед — найдено %d, обновлено %d, ошибок %d", seen, updated, errors)
        if errors == 0:
            try:
                await s.db.x("INSERT OR REPLACE INTO pch_meta(key,value) VALUES('decree_history_v1',?)", (str(now()),))
            except Exception:
                pass

    def spawn(s, coro):
        t = asyncio.create_task(coro)
        s.tasks.add(t)
        t.add_done_callback(s.tasks.discard)
        return t

    async def notify_loop(s):
        """Каждые 5 минут: напоминаем подписантам про готовый бонус и накопившуюся выручку бизнеса."""
        log.info("Напоминания включены (цикл 5 мин)")
        while True:
            await asyncio.sleep(300)
            try:
                self_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
                if self_url:  # keep-alive: не даём хостингу усыпить сервис между входящими событиями
                    try:
                        async with s.http.get(self_url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                            await r.text()
                    except Exception as e:
                        log.warning("keep-alive пинг %s: %s", self_url, e)
                await expire_duels(s)  # ставки истёкших дуэлей возвращаем, даже если игроки молчат
                for u in await s.db.q("SELECT id,last_bonus FROM users WHERE notify=1"):
                    uid, t = u["id"], now()
                    if u["last_bonus"] and t - u["last_bonus"] >= 20 * 3600:
                        marker = (uid, "bonus", u["last_bonus"])
                        if marker not in s.notified:
                            s.notified.add(marker)
                            await s.send(uid, "🎁 Ваш бонус готов! Забрать: /бонус", "bonus")
                    brows = await s.db.q("SELECT biz_id,lvl,last_collect FROM biz WHERE user_id=?", (uid,))
                    if brows:
                        marker_val = max(r["last_collect"] or 0 for r in brows)
                        amt = sum(biz_inc(r["biz_id"], r["lvl"]) * min(t - (r["last_collect"] or t), BIZ_CAP_H * 3600) / 3600 for r in brows)
                        if marker_val and t - marker_val >= 3600 and amt >= 1000:
                            marker = (uid, "biz", marker_val)
                            if marker not in s.notified:
                                s.notified.add(marker)
                                await s.send(uid, f"💼 С бизнесов накопилось около {fm(int(amt))}. Собрать: /бизнес собрать", "business")
                if len(s.notified) > 20000:
                    s.notified.clear()
            except Exception:
                log.exception("notify_loop")

    async def durak_loop(s):
        """Каждые 20 секунд проверяем таймеры ходов в «Дураке» (3 минуты на ход)."""
        while True:
            await asyncio.sleep(20)
            try:
                await durak_tick(s)
            except Exception:
                log.exception("durak_loop")

    async def poll(s):
        """Long Poll. Позицию (ts) храним между обрывами связи — события не теряются."""
        server = key = ts = None
        while True:
            try:
                if not server:
                    r = await s.vk("groups.getLongPollServer", group_id=VK_ID)
                    server, key, ts = r["server"], r["key"], r["ts"]
                    log.info("Long Poll подключён")
                async with s.http.get(server, params=dict(act="a_check", key=key, ts=ts, wait=25),
                                      timeout=aiohttp.ClientTimeout(total=45)) as resp:
                    d = await resp.json(content_type=None)
                if "failed" in d:
                    if d["failed"] == 1:
                        ts = d["ts"]
                    else:
                        server = None
                    continue
                ts = d["ts"]
                for upd in d.get("updates", []):
                    s.spawn(s.handle(upd))
            except Exception as e:
                log.warning("Long Poll: %s", e)
                await asyncio.sleep(2)

    async def callback(s, request):
        """Callback API: ВК присылает события POST-запросом, это же будит усыплённое приложение."""
        try:
            d = await request.json()
        except Exception:
            return web.Response(text="ok")
        if d.get("type") == "confirmation":
            log.info("callback: подтверждение от ВК")
            return web.Response(text=VK_CONFIRM or "ok")
        log.info("callback: событие %s (event_id=%s)", d.get("type"), d.get("event_id"))
        if VK_SECRET and d.get("secret") != VK_SECRET:
            log.warning("callback: неверный секрет от ВК — запрос отклонён (проверьте VK_SECRET)")
            return web.Response(text="forbidden", status=403)
        eid = d.get("event_id")
        if eid:
            if eid in s.seen:
                return web.Response(text="ok")
            s.seen[eid] = 1
            if len(s.seen) > 1000:
                s.seen.pop(next(iter(s.seen)))
        try:
            await asyncio.wait_for(s.ready.wait(), 20)
            await asyncio.wait_for(asyncio.shield(s.spawn(s.handle(d))), 4)  # ВК ждёт ответ ~5 с
        except asyncio.TimeoutError:
            pass
        return web.Response(text="ok")

    # ── Данные ──
    async def user(s, uid):
        u = await s.db.q1("SELECT * FROM users WHERE id=?", (uid,))
        if not u:
            try:
                r = await s.vk("users.get", user_ids=uid)
                name = f"{r[0]['first_name']} {r[0]['last_name']}"
            except Exception:
                name = f"id{uid}"
            await s.db.x("INSERT OR IGNORE INTO users(id,name,money,created) VALUES(?,?,?,?)",
                         (uid, name, START_MONEY, now()))
            u = await s.db.q1("SELECT * FROM users WHERE id=?", (uid,))
        return u

    async def assets(s, uid):
        return [(r["kind"], r["item_id"]) for r in
                await s.db.q("SELECT kind,item_id FROM assets WHERE user_id=?", (uid,))]

    async def clan(s, cid):
        return await s.db.q1("SELECT * FROM clans WHERE id=?", (cid,))

    async def balance(s, uid):
        return (await s.db.q1("SELECT money FROM users WHERE id=?", (uid,)))["money"]

    async def spend(s, uid, amt):
        return await s.db.x("UPDATE users SET money=money-? WHERE id=? AND money>=?", (amt, uid, amt)) > 0

    # ── Журнал денег, достижения, задания ──
    async def ledger(s, uid, delta, reason):
        """Запись в историю игрока (деньги уже изменены отдельно — см. give_money/record_spend)."""
        await s.db.x("INSERT INTO pch_ledger(user_id,ts,delta,reason) VALUES(?,?,?,?)",
                     (uid, now(), int(delta), str(reason)[:80]))

    async def give_money(s, uid, delta, reason):
        await s.db.x("UPDATE users SET money=money+? WHERE id=?", (int(delta), uid))
        await s.ledger(uid, delta, reason)

    async def record_spend(s, uid, amt, reason):
        await s.ledger(uid, -amt, reason)

    async def set_bonus(s, uid):
        """(бонус к доходу, id сета) — 0.10, если надет полный сет, иначе (0, 0)."""
        worn = {r["item_id"] for r in await s.db.q("SELECT item_id FROM pch_worn WHERE user_id=?", (uid,))}
        if not worn:
            return 0.0, 0
        members = defaultdict(set)
        for r in await s.db.q("SELECT set_id,item_id FROM pch_set_items"):
            members[r["set_id"]].add(r["item_id"])
        for sid, ids in members.items():
            if ids and ids <= worn:
                return 0.10, sid
        return 0.0, 0

    async def income_mult(s, u, ass):
        bonus, _ = await s.set_bonus(u["id"])
        return mult(u, ass) * (1 + bonus)

    async def grant_ach(s, uid, aid):
        """Выдаёт достижение один раз. Возвращает строку для дописывания к ответу или ''."""
        if aid not in ACHIEVEMENTS:
            return ""
        if not await s.db.x("INSERT OR IGNORE INTO pch_ach(user_id,ach_id,ts) VALUES(?,?,?)",
                            (uid, aid, now())):
            return ""
        reward = ACHIEVEMENTS[aid][2]
        await s.give_money(uid, reward, f"ach:{aid}")
        return f"\n🏆 Достижение «{ACHIEVEMENTS[aid][0]}»: +{fm(reward)}"

    async def check_achs(s, u):
        """Достижения по состоянию: уровень, баланс, бизнесы. u — актуальная строка."""
        out, lv = [], lvl_of(u["xp"])
        if lv >= 10:
            out.append(await s.grant_ach(u["id"], "lvl10"))
        if lv >= 25:
            out.append(await s.grant_ach(u["id"], "lvl25"))
        if lv >= 50:
            out.append(await s.grant_ach(u["id"], "lvl50"))
        if u["money"] >= 100_000:
            out.append(await s.grant_ach(u["id"], "rich_100k"))
        if u["money"] >= 10_000_000:
            out.append(await s.grant_ach(u["id"], "rich_10m"))
        nb = (await s.db.q1("SELECT COUNT(*) n FROM biz WHERE user_id=?", (u["id"],)))["n"]
        if nb >= 1:
            out.append(await s.grant_ach(u["id"], "biz1"))
        if nb >= len(BUSINESSES):
            out.append(await s.grant_ach(u["id"], "biz_all"))
        return "".join(out)

    async def ensure_quests(s, uid):
        day = today_str()
        for qid, kind, _, need, _ in random.Random(f"{uid}:{day}").sample(QUEST_POOL, 3):
            await s.db.x("INSERT OR IGNORE INTO pch_quests(user_id,day,quest_id,kind,need) VALUES(?,?,?,?,?)",
                         (uid, day, qid, kind, need))
        return await s.db.q("SELECT * FROM pch_quests WHERE user_id=? AND day=? ORDER BY rowid", (uid, day))

    async def quest_progress(s, uid, kind, amount=1):
        if amount:
            await s.db.x("UPDATE pch_quests SET progress=MIN(need,progress+?) WHERE user_id=? AND day=? AND kind=?",
                         (amount, uid, today_str(), kind))

    async def claim_quests(s, uid):
        """Забирает награды за выполненные задания дня. → (сумма, число заданий)"""
        total, cnt = 0, 0
        for r in await s.ensure_quests(uid):
            q = QUEST_BY_ID.get(r["quest_id"])
            if q and not r["claimed"] and r["progress"] >= r["need"]:
                if await s.db.x("UPDATE pch_quests SET claimed=1 WHERE user_id=? AND day=? AND quest_id=? AND claimed=0",
                                (uid, r["day"], r["quest_id"])):
                    total += q[4]
                    cnt += 1
        if total:
            await s.give_money(uid, total, "quests")
        return total, cnt

    async def maybe_ref_stage(s, u):
        """Второй этап партнёрки: когда приглашённый дошёл до 5 уровня, обоим ещё REF_SECOND."""
        if not u.get("ref_by") or u.get("ref_paid") or lvl_of(u.get("xp", 0)) < 5:
            return False
        if not await s.db.x("UPDATE users SET ref_paid=1 WHERE id=? AND ref_paid=0 AND ref_by!=0", (u["id"],)):
            return False
        owner = await s.db.q1("SELECT id,name,refs FROM users WHERE id=?", (u["ref_by"],))
        await s.give_money(u["id"], REF_SECOND, "ref_stage2")
        await s.send(u["id"], f"🤝 Вы дошли до 5 уровня по партнёрке! Вторым этапом вам начислено {fm(REF_SECOND)}. "
                              f"Дальше — к новым целям: /задания", "partner")
        if owner:
            await s.give_money(owner["id"], REF_SECOND, "ref_stage2")
            await s.send(owner["id"], f"🤝 Ваш реферал {ln(u)} дошёл до 5 уровня — вторым этапом вам начислено "
                                      f"{fm(REF_SECOND)}!", "partner")
            await s.grant_ach(owner["id"], "ref1")
            if owner["refs"] >= 10:
                await s.grant_ach(owner["id"], "ref10")
        return True

    async def clan_defense(s, cid):
        """Сумма защиты домов активных бойцов клана — снижает добычу при проигрыше."""
        rows = await s.db.q("SELECT a.item_id FROM assets a JOIN users u ON u.id=a.user_id "
                            "WHERE u.clan_id=? AND a.kind='house' AND u.last_seen>=?", (cid, now() - ACTIVE_WINDOW))
        return sum(HOUSES[r["item_id"]][4] for r in rows if r["item_id"] in HOUSES)

    async def clan_power(s, clan):
        ms = await s.db.q("SELECT id,xp,vip_until,prestige,last_seen FROM users WHERE clan_id=? AND last_seen>=?",
                          (clan["id"], now() - ACTIVE_WINDOW))  # в бою только активные за 7 дней
        rows = await s.db.q("SELECT user_id,kind,item_id FROM assets WHERE user_id IN "
                            "(SELECT id FROM users WHERE clan_id=?)", (clan["id"],))
        by = defaultdict(list)
        for r in rows:
            by[r["user_id"]].append((r["kind"], r["item_id"]))
        total = sum(power(m, by[m["id"]]) for m in ms)
        return int(total * (1 + 0.1 * (clan["lvl"] - 1))), len(ms)

    # ── Права ──
    def can(s, uid, perm):
        if uid == OWNER:
            return True
        r = s.admins.get(uid)
        return bool(r) and perm in s.roles.get(r, ())

    async def need(s, c, perm):
        if s.can(c.uid, perm):
            return True
        await c.reply("⛔ Недостаточно прав.")
        return False

    async def owner_only(s, c):
        if c.uid == OWNER:
            return True
        await c.reply("⛔ Только для владельца бота.")
        return False

    def protected(s, c, tid):
        return tid == OWNER or (tid in s.admins and c.uid != OWNER)

    async def log_a(s, admin, action, target=0, info=""):
        await s.db.x("INSERT INTO alog(ts,admin,action,target,info) VALUES(?,?,?,?,?)",
                     (now(), admin, action, target, info))

    # ── Разбор цели и аргументов ──
    async def target(s, c, text=None):
        """Ищет пользователя: @упоминание, ссылка, ответ на сообщение. → (uid|None, остаток текста)."""
        text = c.raw if text is None else text
        m = MENT.search(text)
        if m:
            return int(m[1]), (text[:m.start()] + " " + text[m.end():]).strip()
        for tok in text.split():
            r = LINK.fullmatch(tok)
            if not r:
                continue
            rest = " ".join(t for t in text.split() if t != tok)
            sn, idm = r[1], re.fullmatch(r"id(\d+)", r[1])
            if idm:
                return int(idm[1]), rest
            try:
                o = await s.vk("utils.resolveScreenName", screen_name=sn)
                if isinstance(o, dict) and o.get("type") == "user":
                    return o["object_id"], rest
            except Exception:
                pass
        rm = c.m.get("reply_message")
        if rm and rm.get("from_id", 0) > 0:
            return rm["from_id"], text
        return None, text

    async def punish_args(s, c):
        tid, rest = await s.target(c)
        if not tid or tid <= 0:
            await c.reply("❗ Укажите пользователя: @упоминание, ссылка или ответ на его сообщение.")
            return None
        if s.protected(c, tid):
            await c.reply("🛡 Нельзя применить к администратору.")
            return None
        tk = rest.split()
        dur = parse_dur(tk[0]) if tk else None
        if dur is not None:
            tk = tk[1:]
        return tid, dur, " ".join(tk).strip(" «»\"'") or "не указана"

    # ── Обработка событий ──
    async def handle(s, upd):
        try:
            t, o = upd.get("type"), upd.get("object") or {}
            if t == "message_new":
                await s.on_message(o["message"])
            elif t == "message_event":
                await s.on_event(o)
            elif t in ("like_add", "like_remove", "wall_reply_new", "wall_post_new"):
                await s.on_wall(t, o)
        except Exception:
            log.exception("handler")

    async def post_ok(s, post_id, date=None):
        """True, если посту меньше POST_MAX_AGE. При сбое VK не мешаем получить награду."""
        date = date or s.pdates.get(post_id)
        if not date:
            try:
                r = await s.vk("wall.getById", posts=f"-{VK_ID}_{post_id}")
                date = (r.get("items", []) if isinstance(r, dict) else r)[0]["date"]
            except Exception as e:
                log.warning("wall.getById %s: %s", post_id, e)
                return True
        if len(s.pdates) > 2000:
            s.pdates.clear()
        s.pdates[post_id] = date
        return now() - date < POST_MAX_AGE

    async def reward(s, uid, kind, post_id, amount, text):
        """Награда один раз на пользователя и пост; только за посты младше 4 дней."""
        u = await s.user(uid)
        if u["ban_until"] > now():
            return
        if not await s.post_ok(post_id):
            if (uid, post_id) not in s.warned:
                if len(s.warned) > 5000:
                    s.warned.clear()
                s.warned.add((uid, post_id))
                await s.send(uid, OLD_POST_MSG)
            return
        if await s.db.x("INSERT OR IGNORE INTO rewards(user_id,kind,post_id,ts) VALUES(?,?,?,?)",
                        (uid, kind, post_id, now())) == 0:
            return
        await s.give_money(uid, amount, f"reward_{kind}")
        log.info("награда %s: id%s +%s (пост %s)", kind, uid, amount, post_id)
        await s.quest_progress(uid, kind)  # kind = like/comment совпадает с видом задания
        extra = await s.grant_ach(uid, "like1") if kind == "like" else ""
        await s.send(uid, text + extra, "bonus")

    async def unreward(s, uid, post_id):
        """Лайк убран — награда списывается (баланс может уйти в минус)."""
        if await s.db.x("DELETE FROM rewards WHERE user_id=? AND kind='like' AND post_id=?", (uid, post_id)):
            await s.give_money(uid, -LIKE_REWARD, "unreward_like")
            log.info("лайк убран: id%s −%s (пост %s)", uid, LIKE_REWARD, post_id)
            await s.send(uid, f"💔 Лайк убран — {fm(LIKE_REWARD)} списано.")

    async def on_wall(s, t, o):
        mine = -VK_ID
        if t in ("like_add", "like_remove"):
            if o.get("object_type") != "post" or o.get("object_owner_id") != mine or o.get("liker_id", 0) <= 0:
                return
            if t == "like_add":
                await s.reward(o["liker_id"], "like", o["object_id"], LIKE_REWARD,
                               f"❤️ Спасибо за лайк! Вам начислено {fm(LIKE_REWARD)}")
            else:
                await s.unreward(o["liker_id"], o["object_id"])
        elif t == "wall_reply_new":
            log.info("комментарий: %s", {k: o.get(k) for k in ("id", "from_id", "post_id", "owner_id", "post_owner_id")})
            owner = o.get("post_owner_id", o.get("owner_id"))  # в Callback API поле зовётся по-разному
            ok = len((o.get("text") or "").strip()) >= 3 or o.get("attachments")
            if owner in (mine, None) and o.get("post_id") and o.get("from_id", 0) > 0 and ok:
                await s.reward(o["from_id"], "comment", o["post_id"], COMMENT_REWARD,
                               f"💬 Спасибо за комментарий! Вам начислено {fm(COMMENT_REWARD)}")
        elif t == "wall_post_new":
            if o.get("id") and o.get("date"):
                s.pdates[o["id"]] = o["date"]
            try:
                if await s.fix_post(o):
                    log.info("приписка добавлена к посту %s", o["id"])
            except Exception as e:
                log.warning("wall.edit поста %s: %s", o.get("id"), e)

    async def _fetch_post(s, post_id):
        if not post_id:
            return None
        try:
            r = await s.vk("wall.getById", posts=f"-{VK_ID}_{post_id}")
            items = r.get("items") if isinstance(r, dict) else r
            return items[0] if items else None
        except Exception:
            return None

    async def fix_post(s, o, _retry=True):
        """Добавляет (или обновляет) приписку. True — пост изменён. Если вложения нельзя безопасно
        переслать в wall.edit, пост пропускается — лучше без приписки, чем потерять вложение.
        При неполном событии или неудачном edit пост перечитывается через wall.getById и пробуется ещё раз."""
        if not post_author_ok(o):
            return False
        if o.get("copy_history") or o.get("post_type") not in (None, "post"):
            return False
        text = suffixed(o.get("text"))
        if text is None:
            return False
        att = build_att(o)
        if att is None:
            if _retry:
                fresh = await s._fetch_post(o.get("id"))
                if fresh:
                    return await s.fix_post(fresh, _retry=False)
            log.warning("пост %s: нестандартные вложения, пропущен", o.get("id"))
            return False
        p = dict(owner_id=-VK_ID, post_id=o["id"], message=text)
        if att:
            p["attachments"] = ",".join(att)
        if o.get("signer_id"):
            p["signed"] = 1
        try:
            await s.vk("wall.edit", **p)
        except Exception:
            if _retry:
                fresh = await s._fetch_post(o.get("id"))
                if fresh:
                    return await s.fix_post(fresh, _retry=False)
            raise
        return True

    async def fix_all(s, limit, notify, mark_key=None):
        """Проходит по всем постам сообщества и добавляет приписку. Можно запускать повторно."""
        done = skipped = errors = offset = 0
        last, stop = "", False
        try:
            while not stop:
                r = await s.vk("wall.get", owner_id=-VK_ID, count=100, offset=offset, filter="owner")
                items = r.get("items") or []
                if not items:
                    break
                for o in items:
                    try:
                        if await s.fix_post(o):
                            done += 1
                            await asyncio.sleep(0.4)
                        else:
                            skipped += 1
                    except VKError as e:
                        errors, last = errors + 1, str(e)
                        if e.code in (5, 6, 9, 15, 29, 214):  # права или лимиты — дальше нет смысла
                            stop = True
                            break
                    except Exception as e:
                        errors, last = errors + 1, str(e)
                    if limit and done >= limit:
                        stop = True
                        break
                offset += 100
                if offset >= r.get("count", 0):
                    break
        except Exception as e:
            errors, last = errors + 1, str(e)
        finally:
            s.fixing = False
            if mark_key and not errors:
                try:
                    await s.db.x("INSERT OR REPLACE INTO pch_meta(key,value) VALUES(?,?)", (mark_key, "1"))
                except Exception:
                    pass
        await s.send(notify, f"🛠 Приписка к постам: изменено {done}, пропущено {skipped} (уже есть, репосты, "
                             f"нестандартные вложения), ошибок {errors}." + (f"\nПоследняя ошибка: {last}" if last else ""))

    async def referral(s, u, code):
        """Партнёрка: новичок пришёл по ссылке — награда обоим. Вызывается один раз, при первом сообщении."""
        owner = await s.db.q1("SELECT id,name FROM users WHERE ref_code=?", (code.lower(),))
        if not owner or owner["id"] == u["id"] or u["ref_by"]:
            return
        await s.db.x("UPDATE users SET ref_by=? WHERE id=?", (owner["id"], u["id"]))
        await s.db.x("UPDATE users SET refs=refs+1 WHERE id=?", (owner["id"],))
        await s.give_money(u["id"], REF_FIRST, "ref_stage1")
        await s.give_money(owner["id"], REF_FIRST, "ref_stage1")
        log.info("партнёрка: id%s пригласил id%s", owner["id"], u["id"])
        stage2 = f"Ещё {fm(REF_SECOND)} каждому — когда новичок дойдёт до 5 уровня."
        await s.send(u["id"], f"🤝 Вы зарегистрировались по партнёрке {ln(owner)}. "
                              f"Вам обоим начислено {fm(REF_FIRST)}! {stage2}", "partner")
        await s.send(owner["id"], f"🤝 По вашей ссылке зарегистрировался {ln(u)}. "
                                  f"Вам обоим начислено {fm(REF_FIRST)}! {stage2}", "partner")

    # ── Репорты ──
    def report_admins(s):
        """Кому уходят репорты: владелец и все админы, у чьей роли есть право reports."""
        return [OWNER] + [u for u, role in s.admins.items() if u != OWNER and "reports" in s.roles.get(role, ())]

    async def render_report(s, r, viewer):
        u = await s.user(r["user_id"])
        head = f"РЕПОРТ №{r['id']}"
        body = (f"\n━━━━━━━━━━━━━━\n👤 От: {ln(u)} (id{u['id']})\n🕒 {dt(r['ts'])}\n💬 «{r['text']}»\n"
                f"━━━━━━━━━━━━━━")
        if r["status"] == "open":
            return f"🚨 {head}{body}\nНажмите «Принять» или напишите /принять {r['id']}"
        adm = await s.user(r["admin"])
        if r["status"] == "taken":
            if viewer == r["admin"]:
                return f"✅ {head} — принят вами{body}\nОтветьте: /ответ #{r['id']} «текст»\nОдин ответ — и репорт закроется."
            return f"🔒 {head} — принят админом {ln(adm)}{body}"
        return f"✔️ {head} — закрыт, ответил {ln(adm)}{body}"

    async def take_report(s, rid, uid):
        """Атомарно принимает репорт. Возвращает (статус, репорт): ok / mine / taken / closed / none."""
        n = await s.db.x("UPDATE pch_reports SET status='taken',admin=?,taken_ts=? WHERE id=? AND status='open'",
                         (uid, now(), rid))
        r = await s.db.q1("SELECT * FROM pch_reports WHERE id=?", (rid,))
        if not r:
            return "none", None
        if n:
            return "ok", r
        if r["status"] == "taken":
            return ("mine" if r["admin"] == uid else "taken"), r
        return "closed", r

    async def refresh_report(s, rid):
        """Обновляет сообщение с репортом у всех админов (кто принял, закрыт ли)."""
        r = await s.db.q1("SELECT * FROM pch_reports WHERE id=?", (rid,))
        att = s.media.get("report")
        for m in await s.db.q("SELECT * FROM pch_report_msgs WHERE report_id=?", (rid,)):
            if not m["msg_id"]:
                continue
            p = dict(peer_id=m["peer_id"], message_id=m["msg_id"],
                     message=(await s.render_report(r, m["peer_id"]))[:4000])
            if att:
                p["attachment"] = att[0]
            try:
                await s.vk("messages.edit", **p)
            except Exception as e:
                log.warning("edit репорта %s у id%s: %s", rid, m["peer_id"], e)

    async def on_event(s, o):
        """Нажатие callback-кнопки. Событие message_event."""
        uid, peer, eid = o.get("user_id"), o.get("peer_id"), o.get("event_id")
        pl = o.get("payload")
        if isinstance(pl, str):
            try:
                pl = json.loads(pl)
            except Exception:
                pl = {}
        pl = pl if isinstance(pl, dict) else {}
        cmd = pl.get("cmd")
        cmid = o.get("conversation_message_id") or o.get("message_id") or 0

        async def answer(text):
            try:
                await s.vk("messages.sendMessageEventAnswer", event_id=eid, user_id=uid, peer_id=peer,
                           event_data=json.dumps({"type": "show_snackbar", "text": text[:90]}, ensure_ascii=False))
            except Exception as e:
                log.warning("ответ на кнопку: %s", e)

        async def edit(text, kb_str=None):
            if not cmid:
                return False
            pp = dict(peer_id=peer, message_id=cmid, message=text[:4000])
            if kb_str:
                pp["keyboard"] = kb_str
            try:
                await s.vk("messages.edit", **pp)
                return True
            except Exception as e:
                log.warning("edit по кнопке: %s", e)
                return False

        def num(v, default=0):
            try:
                return int(v)
            except Exception:
                return default

        async with s.locks[uid]:
            if cmd == "take":
                if not str(pl.get("id", "")).isdigit():
                    return await answer("Неизвестное действие")
                if not s.can(uid, "reports"):
                    return await answer("⛔ Нет прав на репорты")
                st, r = await s.take_report(int(pl["id"]), uid)
                await answer({"ok": "✅ Принято. Ответьте: /ответ «текст»", "mine": "Вы уже приняли этот репорт",
                              "taken": "🔒 Уже принят другим админом", "closed": "Репорт уже закрыт",
                              "none": "Репорт не найден"}[st])
                if st == "ok":
                    log.info("репорт №%s принят id%s", r["id"], uid)
                    await s.refresh_report(r["id"])
                return
            if cmd == "bc":  # подтверждение рассылки
                token = str(pl.get("token", ""))
                pend = s.pending_broadcast.get(token)
                if not pend or pend[0] != uid or now() - pend[2] > 600:
                    return await answer("⛔ Подтверждение недействительно или истекло (10 мин)")
                if not s.can(uid, "broadcast"):
                    return await answer("⛔ Нет прав на рассылку")
                del s.pending_broadcast[token]
                if pl.get("ok"):
                    s.spawn(do_broadcast(s, uid, pend[1]))
                    await answer("📢 Рассылка запущена")
                    await edit(f"📢 Рассылка отправлена:\n{pend[1]}")
                else:
                    await answer("❌ Рассылка отменена")
                    await edit("❌ Рассылка отменена.")
                return
            if cmd == "season":
                if pl.get("act") != "start":
                    return await answer("Неизвестное действие")
                if uid != OWNER:
                    return await answer("⛔ Новый сезон может начать только владелец")
                n = await season_start_reset(s, uid)
                s.spawn(season_announce(s, n))
                await answer(f"🎉 Сезон {n} начался!")
                return await edit(f"🎉 Сезон {n} начался!\nВсе аккаунты, бизнесы и кланы сброшены. "
                                  "Уровень каждого игрока сохранён. Оповещение уходит во все чаты и лички.")
            if cmd == "faction_inv":
                text = await faction_invite_respond(s, num(pl.get("iid")), uid, pl.get("act") == "accept")
                await answer(text.split("\n")[0])
                return await edit(text)
            if cmd == "arrest_act":
                err, text, kb_str, _sess = await arrest_apply_action(s, num(pl.get("aid")), uid, str(pl.get("act") or ""))
                await answer((err or text or "Готово").split("\n")[0])
                if err:
                    return
                return await edit(text, kb_str)
            if cmd == "act":
                act = pl.get("act")
                if act == "bonus":
                    text, _ = await do_bonus(s, uid)
                    await answer(text.split("\n")[0])
                    return await edit(text)
                if act == "work":
                    text, _ = await do_work(s, uid)
                    await answer(text.split("\n")[0])
                    return await edit(text)
                if act == "quests":
                    text, ready = await quests_text(s, uid)
                    kb = ikb([[("🎁 Забрать награду", {"cmd": "act", "act": "quests_claim"}, "positive")]]) if ready else None
                    await answer("📋 Задания на сегодня")
                    return await edit(text, kb)
                if act == "quests_claim":
                    total, cnt = await s.claim_quests(uid)
                    await answer(f"🎁 +{fm(total)} за задания" if cnt else "Пока нечего забирать")
                    text, ready = await quests_text(s, uid)
                    kb = ikb([[("🎁 Забрать награду", {"cmd": "act", "act": "quests_claim"}, "positive")]]) if ready else None
                    return await edit(text, kb)
                if act == "achs":
                    u = await s.user(uid)
                    await answer("🏆 Достижения")
                    return await edit(await achs_text(s, uid, u["xp"]))
                if act == "biz":
                    text, kb = await render_biz(s, uid)
                    await answer("🏢 Бизнесы")
                    if not await edit(text, kb):
                        await s.send(peer, text, "business", ikb=kb)
                    return
                return await answer("Неизвестное действие")
            if cmd == "casino_menu":
                act = pl.get("act")
                if act == "coin":
                    await answer("🎲 Монетка: /казино <ставка>")
                    return await edit("🎲 МОНЕТКА\nСтавка от 100🍯, максимума нет. Выигрыш ×2.\nПример: /казино 1000", casino_menu_kb())
                if act == "slots":
                    await answer("🎰 Слоты: /слоты <ставка>")
                    return await edit("🎰 СЛОТЫ\nСтавка от 100🍯, максимума нет. Пара ×1.4, три одинаковых — до ×25.\nПример: /слоты 1000", casino_menu_kb())
                if act == "durak":
                    text, kb = await durak_lobby(s, uid)
                    await answer("🃏 Дурак: открытые комнаты ниже")
                    return await edit(text, kb)
                return await answer("Неизвестное действие")
            if cmd == "durak_act":
                act, rid = pl.get("act"), num(pl.get("room"))
                if act == "create_hint":
                    await answer("🃏 Создайте комнату командой ниже")
                    return await edit(durak_create_help())
                if act == "join":
                    text = await durak_join(s, rid, uid, "")
                    await answer(text.split("\n")[0])
                    return await edit(text)
                if act == "start":
                    text = await durak_start_room(s, rid, uid)
                    await answer(text.split("\n")[0])
                    return await edit(text)
                if act in ("leave", "cancel"):
                    text = await durak_leave(s, rid, uid)
                    await answer(text.split("\n")[0])
                    return await edit(text)
                if act == "status":
                    text = await durak_send_hand(s, rid, uid)
                    await answer("🃏 Карты и ход — у вас в личке")
                    return await edit(text)
                return await answer("Неизвестное действие")
            if cmd == "dm":  # ход кнопкой в личке: карта + (для защиты) добьём первую подходящую пару
                text = await durak_do_move(s, num(pl.get("room")), uid, pl.get("act") or "play",
                                           card=num(pl.get("card")) if "card" in pl else None,
                                           target=num(pl.get("target")) or None)
                await answer(text.split("\n")[0])
                return await edit(text)
            if cmd in ("casino", "slots"):
                bet = num(pl.get("bet"))
                if bet < 100:
                    return await answer("🎰 Укажите ставку кнопкой из прошлого сообщения или командой")
                text = await (do_casino(s, uid, bet) if cmd == "casino" else do_slots(s, uid, bet))
                await answer(text.split("\n")[0] + (" " + text.split("\n")[1] if "\n" in text else ""))
                kb = ikb([[("🔁 Ещё раз", {"cmd": cmd, "bet": bet}, "primary")]])
                return await edit(text, kb)
            if cmd == "shop":
                text, kb = await render_shop(s, uid, num(pl.get("page"), 1))
                await answer("🛍 Магазин одежды")
                return await edit(text, kb)
            if cmd == "buy":
                text = await do_buy(s, uid, num(pl.get("id")), confirm=True)
                await answer(text)
                new_text, kb = await render_shop(s, uid, num(pl.get("page"), 1))
                if not await edit(new_text, kb):
                    await s.send(peer, text, "shop")
                return
            if cmd == "ward":
                text, kb = await render_wardrobe(s, uid, num(pl.get("page"), 1))
                await answer("👔 Гардероб")
                return await edit(text, kb)
            if cmd == "wear":
                text = await do_wear_item(s, uid, num(pl.get("id")))
                await answer(text.split("\n")[0])
                new_text, kb = await render_wardrobe(s, uid, num(pl.get("page"), 1))
                if not await edit(new_text, kb):
                    await s.send(peer, text, "wardrobe")
                return
            if cmd == "biz_collect":
                text = await do_biz_collect(s, uid)
                await answer(text.split("\n")[0])
                new_text, kb = await render_biz(s, uid)
                return await edit(new_text, kb)
            if cmd == "biz_buy":
                text = await do_buy_biz(s, uid, num(pl.get("id")))
                await answer(text.split("\n")[0])
                new_text, kb = await render_biz(s, uid)
                return await edit(new_text, kb)
            if cmd == "asset_buy":
                kind, iid = pl.get("kind"), num(pl.get("id"))
                if kind not in CATS or iid not in CATS[kind][2]:
                    return await answer("❌ Такой покупки нет")
                text = await do_buy_asset(s, uid, kind, iid)
                await answer(text.split("\n")[0])
                return await edit(text)
            if cmd == "duel":
                did = num(pl.get("id"))
                text = await (duel_accept(s, did, uid) if pl.get("ok") else duel_decline(s, did, uid))
                await answer(text.split("\n")[0])
                return await edit(text)
            return await answer("Неизвестное действие")

    # ── Одежда ──
    async def outfit_line(s, uid):
        rows = await s.db.q("SELECT c.type,c.name FROM pch_worn w JOIN pch_clothes c ON c.id=w.item_id WHERE w.user_id=?", (uid,))
        by = {r["type"]: r["name"] for r in rows}
        return " · ".join(f"{CLOTH_TYPES[t][0]} {by[t]}" for t in TYPE_ORDER if t in by)

    async def vk_ids(s, method, **params):
        """Постранично собирает id пользователей (groups.getMembers, likes.getList)."""
        out, off = [], 0
        while True:
            r = await s.vk(method, count=1000, offset=off, **params)
            items = r.get("items") or []
            out += [i for i in items if isinstance(i, int) and i > 0]
            off += 1000
            if not items or off >= r.get("count", 0):
                return out

    async def bulk_give(s, uids, item_ids):
        """Выдаёт вещи пачками по 200 человек за запрос. Возвращает число реально новых выдач."""
        n, t = 0, now()
        for i in item_ids:
            for k in range(0, len(uids), 200):
                chunk = uids[k:k + 200]
                q = "INSERT OR IGNORE INTO pch_inventory(user_id,item_id,ts) VALUES " + ",".join(["(?,?,?)"] * len(chunk))
                n += await s.db.x(q, [x for u in chunk for x in (u, i, t)])
        return n

    async def mass_grant(s, owner, label, item_ids, whom, arg):
        """Фоновая массовая выдача: всем зарегистрированным / подписчикам / поставившим лайк. Отчёт — владельцу."""
        note, who, added, total = "", "", 0, 0
        try:
            if whom == "all":
                who = "всем зарегистрированным игрокам"
                total = (await s.db.q1("SELECT COUNT(*) n FROM users WHERE started=1"))["n"]
                for i in item_ids:
                    added += await s.db.x("INSERT OR IGNORE INTO pch_inventory(user_id,item_id,ts) "
                                          "SELECT id,?,? FROM users WHERE started=1", (i, now()))
            else:
                if whom == "subs":
                    who = "подписчикам сообщества"
                    uids = await s.vk_ids("groups.getMembers", group_id=VK_ID)
                else:
                    oid, pid = arg
                    who = f"поставившим лайк на пост wall{oid}_{pid}"
                    try:
                        uids = await s.vk_ids("likes.getList", type="post", owner_id=oid, item_id=pid, filter="likes")
                    except VKError as e:
                        if oid != -VK_ID:
                            raise
                        rows = await s.db.q("SELECT user_id FROM rewards WHERE kind='like' AND post_id=?", (pid,))
                        uids = [r["user_id"] for r in rows]
                        note = (f"\n⚠️ ВК не отдал список лайков ({e}). Выдано тем, чьи лайки бот успел засечь, "
                                f"поэтому список может быть неполным.")
                total = len(uids)
                added = await s.bulk_give(uids, item_ids)
            await s.log_a(owner, "massgive", 0, f"{label} → {who}: +{added}")
            msg = (f"✅ Выдано {label} {who}.\n👥 В списке получателей: {total}\n"
                   f"🎁 Новых выдач: {added} (у кого уже было — пропущено){note}")
        except Exception as e:
            log.warning("массовая выдача: %s", e)
            msg = f"❌ Массовая выдача {label} не удалась: {e}"
        finally:
            s.granting = False
        await s.send(owner, msg)

    async def seen_chat(s, peer):
        if peer in s.chats:
            return
        s.chats.add(peer)
        title = ""
        try:
            r = await s.vk("messages.getConversationsById", peer_ids=peer)
            title = r["items"][0]["chat_settings"]["title"]
        except Exception:
            pass
        await s.db.x("INSERT OR REPLACE INTO chats(peer_id,title,seen) VALUES(?,?,?)", (peer, title, now()))

    async def on_action(s, m):
        a, peer = m["action"], m["peer_id"]
        if a["type"] in ("chat_invite_user", "chat_invite_user_by_link"):
            mid = a.get("member_id") or m["from_id"]
            if mid == -VK_ID:
                await s.send(peer, GREET)
            elif mid > 0 and mid != OWNER:
                u = await s.db.q1("SELECT ban_until FROM users WHERE id=?", (mid,))
                if u and u["ban_until"] > now():
                    await s.kick(peer, mid)

    async def on_message(s, m):
        uid, peer = m["from_id"], m["peer_id"]
        if uid <= 0:
            return
        chat = peer > 2_000_000_000
        if chat:
            await s.seen_chat(peer)
        if m.get("action"):
            return await s.on_action(m)
        log.info("msg %s в %s: %s", uid, peer, (m.get("text") or "")[:60])
        u, t = await s.user(uid), now()
        if uid != OWNER:
            if u["ban_until"] > t:
                if chat:
                    await s.kick(peer, uid)
                return
            if u["mute_until"] > t:
                if chat:
                    try:
                        await s.vk("messages.delete", peer_id=peer, cmids=m["conversation_message_id"],
                                   delete_for_all=1)
                    except Exception:
                        pass
                return
        if u.get("jail_until"):
            if u["jail_until"] <= t and uid != OWNER:
                await faction_release(s, uid)  # срок вышел — снимаем тюрьму и розыск
                u["jail_until"] = 0
            elif uid != OWNER:
                peek = parse_cmd(m.get("text", ""), chat)
                if peek and peek[0] not in JAIL_ALLOWED_COMMANDS:
                    await s.send(peer, f"🔒 Вы в тюрьме до {dt(u['jail_until'])[11:16]} (осталось {fdur(u['jail_until'] - t)}). "
                                       f"Причина: {u.get('jail_reason') or 'розыск'}. Игровые команды недоступны.")
                    return
        if t - (u.get("last_seen") or 0) > 300:  # активность для клановых боёв и напоминаний
            await s.db.x("UPDATE users SET last_seen=? WHERE id=?", (t, uid))
            u["last_seen"] = t
        await s.maybe_ref_stage(u)
        just_started = False
        if not u["started"] and await s.db.x("UPDATE users SET started=1 WHERE id=? AND started=0", (uid,)):
            u["started"] = 1
            just_started = True
            if m.get("ref"):  # перешёл по партнёрской ссылке vk.me/club?ref=КОД
                await s.referral(u, str(m["ref"]))
        parsed = parse_cmd(m.get("text", ""), chat)
        if not parsed:
            return
        cmd, raw = parsed
        h = COMMANDS.get(cmd)
        if not h:
            if not chat:
                await s.send(peer, "🐝 Не понял. Напишите «помощь» — покажу все команды.")
            return
        if time.time() - s.last.get(uid, 0) < 0.7:
            return
        s.last[uid] = time.time()
        c = Ctx(s, m, cmd, raw)
        async with s.locks[uid]:
            try:
                c.u = await s.user(uid)
                if just_started:
                    await c.reply(WELCOME)
                await h(s, c)
            except Exception:
                log.exception("command %s", cmd)
                await c.reply("⚠️ Что-то пошло не так. Попробуйте ещё раз чуть позже.")


def parse_cmd(text, chat):
    t = text.strip()
    m = re.match(rf"\[club{VK_ID}\|[^\]]*\][\s,]*", t)
    if m:
        t = t[m.end():]
    if t.startswith(("/", "!")):
        t = t[1:]
    elif chat and not m:
        return None
    p = t.split(None, 1)
    if not p:
        return None
    return p[0].lower().split("@")[0], (p[1].strip() if len(p) > 1 else "")


# ═════════════════════════ Игрок: профиль и валюта ═════════════════════════
@command("start", "старт", "начать", "help", "помощь", "команды", "меню", "menu")
async def h_help(b, c):
    kb = ikb([[("🎁 Бонус", {"cmd": "act", "act": "bonus"}, "positive"),
               ("💼 Работа", {"cmd": "act", "act": "work"}, "positive")],
              [("📋 Задания", {"cmd": "act", "act": "quests"}, "primary"),
               ("🏢 Бизнес", {"cmd": "act", "act": "biz"}, "secondary")]])
    await c.reply(HELP, "help", ikb=kb)


@command("profile", "профиль", "проф", "я")
async def h_profile(b, c):
    tid, _ = await b.target(c)
    u = await b.user(tid) if tid and tid > 0 else c.u
    ass = await b.assets(u["id"])
    nb = (await b.db.q1("SELECT COUNT(*) n FROM biz WHERE user_id=?", (u["id"],)))["n"]
    clan = await b.clan(u["clan_id"]) if u["clan_id"] else None
    fac = await faction_of(b, u["id"])
    fac_line = f"🛡 Фракция: {fac['name']} — {faction_rank_title(fac['direction'], fac['member_rank'])} ({fac['member_rank']})" if fac else None
    jail_line = f"🔒 В тюрьме до {dt(u['jail_until'])[11:16]} — розыск {u.get('jail_reason') or ''}" if u.get("jail_until") and u["jail_until"] > now() else None
    lv = lvl_of(u["xp"])
    role = "👑 Владелец" if u["id"] == OWNER else f"🛡 {b.admins[u['id']]}" if u["id"] in b.admins else ""
    outfit = await b.outfit_line(u["id"])
    sb, sid = await b.set_bonus(u["id"])
    im = mult(u, ass) * (1 + sb)
    n_ach = (await b.db.q1("SELECT COUNT(*) n FROM pch_ach WHERE user_id=?", (u["id"],)))["n"]
    set_name = ""
    if sid:
        row = await b.db.q1("SELECT name FROM pch_sets WHERE id=?", (sid,))
        set_name = row["name"] if row else f"№{sid}"
    nxt = next(((l, w) for l, w in LEVEL_UNLOCKS if l > lv), None)
    lines = [
        f"🐝 Профиль — {ln(u)}{' ⭐' if vip(u) else ''}", "━━━━━━━━━━━━━━",
        f"🆔 ID: {u['id']}" + (f" · {role}" if role else ""),
        f"🏅 Уровень: {lv} ({u['xp']}/{need_xp(lv)} xp)",
        f"💰 Баланс: {fm(u['money'])}",
        f"🏴 Клан: {clan['name'] + (' (лидер)' if clan['leader'] == u['id'] else '') if clan else 'нет'}",
        *([fac_line] if fac_line else []),
        *([jail_line] if jail_line else []),
        f"🏢 Бизнесов: {nb} · 🏠 Домов: {sum(k == 'house' for k, _ in ass)} · "
        f"🚗 Машин: {sum(k == 'car' for k, _ in ass)}",
        f"⚔️ Боевая мощь: {power(u, ass)} · 📈 Бонус к доходу: +{int((im - 1) * 100)}%",
        f"⭐ VIP: {'до ' + dt(u['vip_until']) if u['vip_until'] < PERM_TS and vip(u) else 'навсегда' if vip(u) else 'нет'}",
        f"📅 В игре с {dt(u['created'])[:10]}",
        *([f"👔 Образ: {outfit}"] if outfit else []),
        *([f"🎒 Полный сет: «{set_name}» (+10% к доходу)"] if sid else []),
        *([f"⭐ Престиж: {u.get('prestige', 0)} звёзд (+{u.get('prestige', 0) * 10}% к доходу)"] if u.get("prestige") else []),
        f"🏆 Достижений: {n_ach}/{len(ACHIEVEMENTS)}",
        *([f"🔓 На {nxt[0]} уровне: {nxt[1]}"] if nxt else []),
    ]
    kb = None
    if u["id"] == c.uid:
        kb = ikb([[("🎁 Бонус", {"cmd": "act", "act": "bonus"}, "positive"),
                   ("💼 Работа", {"cmd": "act", "act": "work"}, "positive")],
                  [("📋 Задания", {"cmd": "act", "act": "quests"}, "primary"),
                   ("🏆 Достижения", {"cmd": "act", "act": "achs"}, "secondary")]])
    await c.reply("\n".join(lines), "profile", ikb=kb)


@command("balance", "баланс", "бал")
async def h_balance(b, c):
    await c.reply(f"💰 Баланс: {fm(c.u['money'])}")


async def do_bonus(b, uid):
    # -> (текст, успешно ли): награда растёт от серии, уровня, дохода бизнесов и выходных
    u, t = await b.user(uid), now()
    left = u["last_bonus"] + 20 * 3600 - t
    if left > 0:
        return f"⏳ Бонус уже получен. Следующий через {fdur(left)}.", False
    streak = u["streak"] + 1 if t - u["last_bonus"] <= 48 * 3600 else 1
    ass = await b.assets(uid)
    biz_hour = sum(biz_inc(r["biz_id"], r["lvl"]) for r in await b.db.q("SELECT biz_id,lvl FROM biz WHERE user_id=?", (uid,)))
    sb, _ = await b.set_bonus(uid)
    im = mult(u, ass) * (1 + sb) * event_mult()
    pay = int((1000 + 250 * min(streak, 30) + biz_hour * 0.5 + lvl_of(u["xp"]) * 100) * im * (2 if vip(u) else 1))
    await b.db.x("UPDATE users SET xp=xp+20,last_bonus=?,streak=? WHERE id=?", (t, streak, uid))
    await b.give_money(uid, pay, "bonus")
    extra = await b.grant_ach(uid, "first_bonus") + await b.check_achs(await b.user(uid))
    return (f"🎁 Ежедневный бонус: +{fm(pay)}\n🔥 Серия: {streak} дн. (до 30 — растёт награда)"
            f"{' · ⭐ VIP ×2' if vip(u) else ''}{' · 🌅 выходные ×2' if is_weekend() else ''}"
            f"{lvlup(u, 20)}{extra}"), True


@command("bonus", "бонус", "daily")
async def h_bonus(b, c):
    text, ok = await do_bonus(b, c.uid)
    await c.reply(text, "bonus" if ok else None)


async def do_work(b, uid):
    # -> (текст, успешно ли): зарплата растёт от уровня и ступени должности
    u, t = await b.user(uid), now()
    ass = await b.assets(uid)
    cd = int(1200 * (0.7 if vip(u) else 1) * (1 - cdcut(ass) / 100))
    left = u["last_work"] + cd - t
    if left > 0:
        return f"⏳ Вы ещё отдыхаете. Следующая смена через {fdur(left)}.", False
    lv = lvl_of(u["xp"])
    job, idx = job_of(lv)
    sb, _ = await b.set_bonus(uid)
    im = mult(u, ass) * (1 + sb) * event_mult()
    pay = int((300 + lv * 200) * (1 + 0.4 * idx) * random.uniform(0.75, 1.25) * im)
    xp = random.randint(8, 15) + idx
    await b.db.x("UPDATE users SET xp=xp+?,last_work=? WHERE id=?", (xp, t, uid))
    await b.give_money(uid, pay, "work")
    await b.quest_progress(uid, "work")
    extra = await b.grant_ach(uid, "first_work") + await b.check_achs(await b.user(uid))
    return (f"💼 {job}: смена окончена!\n💰 +{fm(pay)} · ✨ +{xp} xp\n⏱ Следующая смена через {fdur(cd)}"
            f"{' · 🌅 выходные ×2' if is_weekend() else ''}{lvlup(u, xp)}{extra}"), True


@command("work", "работа", "работать")
async def h_work(b, c):
    text, ok = await do_work(b, c.uid)
    await c.reply(text, "work" if ok else None)


@command("pay", "перевод", "дать")
async def h_pay(b, c):
    tid, rest = await b.target(c)
    tk = rest.split()
    amt = parse_amount(tk[0], c.u["money"]) if tk else None
    if not tid or tid <= 0 or tid == c.uid or not amt or amt < 100:
        return await c.reply("💸 Использование: /перевод @user <сумма> (минимум 100)")
    fee = int(amt * (0.02 if vip(c.u) else 0.05))
    t = await b.user(tid)
    if not await b.spend(c.uid, amt):
        return await c.reply(f"❌ Не хватает мёда. Ваш баланс: {fm(c.u['money'])}")
    await b.record_spend(c.uid, amt, "transfer_out")
    await b.give_money(tid, amt - fee, "transfer_in")
    await b.quest_progress(c.uid, "pay")
    await c.reply(f"✅ {ln(t)} получил {fm(amt - fee)}\n💼 Комиссия: {fm(fee)} ({'2%, VIP' if vip(c.u) else '5%'})")
    await b.send(tid, f"💸 Вам переведено {fm(amt - fee)} от {ln(c.u)}. Баланс: /баланс", "bonus")


@command("top", "топ", "рейтинг")
async def h_top(b, c):
    kind = c.args[0].lower() if c.args else ""
    medals = ["🥇", "🥈", "🥉"] + [f"{i}." for i in range(4, 11)]
    if kind in ("неделя", "week", "7", "7д"):
        rows = await b.db.q("SELECT u.id,u.name,SUM(l.delta) earned FROM pch_ledger l JOIN users u ON u.id=l.user_id "
                            "WHERE l.delta>0 AND l.ts>? GROUP BY l.user_id ORDER BY earned DESC LIMIT 10", (now() - 7 * 86400,))
        title, body = "💰 Топ недели (получено за 7 дней)", [f"{medals[i]} {ln(r)} — {fm(r['earned'])}" for i, r in enumerate(rows)]
    elif kind in ("кланы", "клан", "clans"):
        rows = await b.db.q("SELECT name,rating,wins,losses FROM clans ORDER BY rating DESC LIMIT 10")
        title, body = "🏴 Топ кланов", [f"{medals[i]} {r['name']} — 🏆 {r['rating']} ({r['wins']}П/{r['losses']}Пор)"
                                       for i, r in enumerate(rows)]
    else:
        by_lvl = kind in ("уровень", "лвл", "level", "lvl")
        rows = await b.db.q(f"SELECT id,name,money,xp FROM users ORDER BY {'xp' if by_lvl else 'money'} DESC LIMIT 10")
        title = "🏅 Топ по уровню" if by_lvl else "💰 Топ богачей"
        body = [f"{medals[i]} {ln(r)} — {'ур. ' + str(lvl_of(r['xp'])) if by_lvl else fm(r['money'])}"
                for i, r in enumerate(rows)]
    await c.reply(f"{title}\n━━━━━━━━━━━━━━\n" + ("\n".join(body) or "Пока пусто."), "top")



# ═════════════════════════ Казино ═════════════════════════
async def get_bet(c):
    amt = parse_amount(c.args[0], c.u["money"]) if c.args else None
    if not amt or amt < 100:
        await c.reply(f"🎰 Укажите ставку: /{c.cmd} 1000 (минимум 100🍯, максимума нет)")
        return None
    if amt > c.u["money"]:
        await c.reply(f"❌ Не хватает мёда. Баланс: {fm(c.u['money'])}")
        return None
    return amt


async def do_casino(b, uid, bet):
    u = await b.user(uid)
    if not bet or not await b.spend(uid, bet):
        return f"❌ Не хватает мёда. Баланс: {fm(await b.balance(uid))}"
    await b.record_spend(uid, bet, "casino_bet")
    await b.quest_progress(uid, "casino")
    win = random.random() < (CASINO_WIN_VIP if vip(u) else CASINO_WIN)
    if win:
        await b.give_money(uid, bet * 2, "casino_win")
    head = "🎉 Победа! +" + fm(bet) if win else "💀 Проигрыш. −" + fm(bet)
    return f"🎰 Казино «Улей»\n{head}\n💰 Баланс: {fm(await b.balance(uid))}"


def casino_menu_kb():
    return ikb([[("🎲 Монетка", {"cmd": "casino_menu", "act": "coin"}, "primary"),
                 ("🎰 Слоты", {"cmd": "casino_menu", "act": "slots"}, "secondary"),
                 ("🃏 Дурак", {"cmd": "casino_menu", "act": "durak"}, "positive")]])


CASINO_MENU_TEXT = ("🎰 КАЗИНО «Улей» — выберите игру:\n"
                    "🎲 Монетка — /казино <ставка>\n🎰 Слоты — /слоты <ставка>\n"
                    "🃏 Дурак — комнаты 2–4 игрока, банк делят вышедшие: /дурак\n"
                    "Ставки от 100🍯, максимума нет.")


@command("casino", "казино", "монетка")
async def h_casino(b, c):
    if not c.args:  # голое «казино» (в т.ч. кнопка) — меню игр, ставка — уже в конкретной игре
        return await c.reply(CASINO_MENU_TEXT, "casino", ikb=casino_menu_kb())
    bet = await get_bet(c)
    if not bet:
        return
    text = await do_casino(b, c.uid, bet)
    kb = ikb([[("🎲 Ещё раз", {"cmd": "casino", "bet": bet}, "primary"),
               ("🎰 Слоты", {"cmd": "slots", "bet": bet}, "secondary")],
              [("🃏 Дурак", {"cmd": "casino_menu", "act": "durak"}, "positive")]])
    await c.reply(text, "casino", ikb=kb)


async def do_slots(b, uid, bet):
    if not bet or not await b.spend(uid, bet):
        return f"❌ Не хватает мёда. Баланс: {fm(await b.balance(uid))}"
    await b.record_spend(uid, bet, "slots_bet")
    await b.quest_progress(uid, "slots")
    r = random.choices(SLOTS, weights=[w for _, w, _ in SLOTS], k=3)
    syms = {x[0] for x in r}
    k = r[0][2] if len(syms) == 1 else SLOTS_PAIR if len(syms) == 2 else 0
    prize = int(bet * k)
    if prize:
        await b.give_money(uid, prize, "slots_win")
    res = "🎉 Джекпот ×" + str(k) if len(syms) == 1 else f"✨ Пара ×{SLOTS_PAIR}" if k else "💀 Мимо"
    diff = prize - bet
    return (f"🎰 [ {' | '.join(x[0] for x in r)} ]\n{res}: {'+' if diff >= 0 else '−'}{fm(abs(diff))}\n"
            f"💰 Баланс: {fm(await b.balance(uid))}")


@command("slots", "слоты")
async def h_slots(b, c):
    bet = await get_bet(c)
    if not bet:
        return
    text = await do_slots(b, c.uid, bet)
    kb = ikb([[("🎰 Ещё раз", {"cmd": "slots", "bet": bet}, "primary"),
               ("🎲 Казино", {"cmd": "casino", "bet": bet}, "secondary")],
              [("🃏 Дурак", {"cmd": "casino_menu", "act": "durak"}, "positive")]])
    await c.reply(text, "slots", ikb=kb)



# ═════════════════════════ Бизнесы ═════════════════════════
async def do_buy_biz(b, uid, n):
    own = {r["biz_id"] for r in await b.db.q("SELECT biz_id FROM biz WHERE user_id=?", (uid,))}
    if n in own:
        return "У вас уже есть этот бизнес. Улучшить: /бизнес улучшить " + str(n)
    name, em, price, _ = BUSINESSES[n]
    u = await b.user(uid)
    if not await b.spend(uid, price):
        return f"❌ Нужно {fm(price)}, у вас {fm(u['money'])}"
    await b.record_spend(uid, price, f"biz_buy:{n}")
    await b.db.x("INSERT INTO biz(user_id,biz_id,lvl,last_collect) VALUES(?,?,1,?)", (uid, n, now()))
    await b.quest_progress(uid, "buy")
    extra = await b.grant_ach(uid, "biz1") + await b.check_achs(await b.user(uid))
    return f"✅ Куплено: {em} {name}\n📈 Доход: {fm(biz_inc(n, 1))}/ч · забирать: /бизнес собрать{extra}"


async def do_biz_collect(b, uid):
    own = {r["biz_id"]: r for r in await b.db.q("SELECT * FROM biz WHERE user_id=?", (uid,))}
    if not own:
        return "У вас пока нет бизнесов: /бизнес"
    u, t = await b.user(uid), now()
    ass = await b.assets(uid)
    raw = sum(biz_inc(r["biz_id"], r["lvl"]) * min(t - r["last_collect"], BIZ_CAP_H * 3600) / 3600 for r in own.values())
    sb, _ = await b.set_bonus(uid)
    im = mult(u, ass) * (1 + sb)
    ev_roll = random.random()  # редкие события бизнеса: удача/неудача влияют на этот сбор
    if ev_roll < 0.08:
        ev_mult, ev_text = 1.5, "\n🎉 Удачный день: поставщик переплатил, выручка ×1.5!"
    elif ev_roll < 0.13:
        ev_mult, ev_text = 0.5, "\n🔧 Поломка оборудования: выручка вполовину. Починили!"
    else:
        ev_mult, ev_text = 1.0, ""
    pay = int(raw * im * event_mult() * ev_mult)
    if pay <= 0:
        return "⏳ Пока нечего собирать."
    await b.db.x("UPDATE biz SET last_collect=? WHERE user_id=?", (t, uid))
    await b.db.x("UPDATE users SET xp=xp+10 WHERE id=?", (uid,))
    await b.give_money(uid, pay, "biz_collect")
    await b.quest_progress(uid, "collect")
    extra = await b.check_achs(await b.user(uid))
    return (f"💼 Выручка собрана: +{fm(pay)}\n📈 Бонус к доходу: +{int((im - 1) * 100)}%"
            f"{' · 🌅 выходные ×2' if is_weekend() else ''}{ev_text}{lvlup(u, 10)}{extra}")


async def render_biz(b, uid):
    own = {r["biz_id"]: r for r in await b.db.q("SELECT * FROM biz WHERE user_id=?", (uid,))}
    t = now()
    lines = ["🏢 БИЗНЕСЫ", "━━━━━━━━━━━━━━"]
    if own:
        lines.append("Ваши:")
        for bid, r in own.items():
            pend = int(biz_inc(bid, r["lvl"]) * min(t - r["last_collect"], BIZ_CAP_H * 3600) / 3600)
            lines.append(f"{BUSINESSES[bid][1]} #{bid} {BUSINESSES[bid][0]} · ур.{r['lvl']} · "
                         f"{fm(biz_inc(bid, r['lvl']))}/ч · накоплено {fm(pend)}")
        lines.append("")
    lines.append("Магазин:")
    for bid, (name, em, price, inc) in BUSINESSES.items():
        lines.append(f"{em} #{bid} {name} — {fm(price)} · {fm(inc)}/ч{' ✅' if bid in own else ''}")
    lines += ["━━━━━━━━━━━━━━", "/бизнес купить N · собрать · улучшить N · продать N",
              f"Доход копится до {BIZ_CAP_H} ч. Улучшение до ур.{BIZ_MAX_LVL}: +60% дохода за уровень."]
    if is_weekend():
        lines.append("🌅 Выходные: выручка при сборе ×2!")
    rows = []
    if own:
        rows.append([("💼 Собрать выручку", {"cmd": "biz_collect"}, "positive")])
    buyable = [(bid, v) for bid, v in BUSINESSES.items() if bid not in own]
    for i in range(0, len(buyable), 2):
        rows.append([(f"{v[1]} {v[0]}", {"cmd": "biz_buy", "id": bid}, "primary") for bid, v in buyable[i:i + 2]])
    return "\n".join(lines), (ikb(rows) if rows else None)


@command("бизнес", "бизнесы", "business", "biz")
async def h_biz(b, c):
    a = c.args
    sub = a[0].lower() if a else ""
    n = int(a[1]) if len(a) > 1 and a[1].isdigit() else 0
    if sub in ("купить", "buy"):
        if n not in BUSINESSES:
            return await c.reply("Укажите номер: /бизнес купить 1")
        return await c.reply(await do_buy_biz(b, c.uid, n), "business")
    own = {r["biz_id"]: r for r in await b.db.q("SELECT * FROM biz WHERE user_id=?", (c.uid,))}
    if sub in ("улучшить", "up"):
        if n not in own:
            return await c.reply("Укажите номер вашего бизнеса: /бизнес улучшить 1")
        lv = own[n]["lvl"]
        if lv >= BIZ_MAX_LVL:
            return await c.reply("⭐ Бизнес уже максимального уровня.")
        cost = BUSINESSES[n][2] * lv
        if not await b.spend(c.uid, cost):
            return await c.reply(f"❌ Улучшение стоит {fm(cost)}")
        await b.record_spend(c.uid, cost, f"biz_up:{n}")
        await b.db.x("UPDATE biz SET lvl=lvl+1 WHERE user_id=? AND biz_id=?", (c.uid, n))
        await b.quest_progress(c.uid, "buy")
        return await c.reply(f"⬆️ {BUSINESSES[n][1]} {BUSINESSES[n][0]} → ур. {lv + 1}\n📈 Доход: {fm(biz_inc(n, lv + 1))}/ч")
    if sub in ("продать", "sell"):
        if n not in own:
            return await c.reply("Укажите номер вашего бизнеса: /бизнес продать 1")
        back = int(BUSINESSES[n][2] * 0.6)
        await b.db.x("DELETE FROM biz WHERE user_id=? AND biz_id=?", (c.uid, n))
        await b.give_money(c.uid, back, f"biz_sell:{n}")
        return await c.reply(f"💸 Продано за {fm(back)} (60% цены)")
    if sub in ("собрать", "collect", "сбор"):
        text = await do_biz_collect(b, c.uid)
        return await c.reply(text, "business" if text.startswith("💼") else None)
    text, kb = await render_biz(b, c.uid)
    await c.reply(text, "business", ikb=kb)



# ═════════════════════════ Дома и машины ═════════════════════════
def a_desc(kind, it):
    return f"+{it[3]}% к доходу · 🛡{it[4]}" if kind == "house" else f"⚔{it[3]} · −{it[4]}% кулдауна работы"


async def do_buy_asset(b, uid, kind, n):
    em, title, cat, word = CATS[kind]
    own = {i for k, i in await b.assets(uid) if k == kind}
    if n in own:
        return "Это у вас уже есть."
    it = cat[n]
    if not await b.spend(uid, it[2]):
        return f"❌ Нужно {fm(it[2])}, у вас {fm((await b.user(uid))['money'])}"
    await b.record_spend(uid, it[2], f"{kind}_buy:{n}")
    await b.db.x("INSERT INTO assets(user_id,kind,item_id) VALUES(?,?,?)", (uid, kind, n))
    await b.quest_progress(uid, "buy")
    extra = await b.check_achs(await b.user(uid))
    return f"✅ Куплено: {it[1]} {it[0]}\n{a_desc(kind, it)}{extra}"


async def assets_cmd(b, c, kind):
    em, title, cat, word = CATS[kind]
    own = {i for k, i in await b.assets(c.uid) if k == kind}
    a = c.args
    sub = a[0].lower() if a else ""
    n = int(a[1]) if len(a) > 1 and a[1].isdigit() else 0
    if sub in ("купить", "buy"):
        if n not in cat:
            return await c.reply(f"Укажите номер: /{word} купить 1")
        return await c.reply(await do_buy_asset(b, c.uid, kind, n), kind)
    if sub in ("продать", "sell"):
        if n not in own:
            return await c.reply(f"Укажите номер вашего имущества: /{word} продать 1")
        back = int(cat[n][2] * 0.7)
        await b.db.x("DELETE FROM assets WHERE user_id=? AND kind=? AND item_id=?", (c.uid, kind, n))
        await b.give_money(c.uid, back, f"{kind}_sell:{n}")
        return await c.reply(f"💸 {cat[n][0]} продан(а) за {fm(back)} (70% цены)")
    lines = [f"{em} {title.upper()}", "━━━━━━━━━━━━━━"]
    for i, it in cat.items():
        lines.append(f"{it[1]} #{i} {it[0]} — {fm(it[2])}\n     {a_desc(kind, it)}{' ✅' if i in own else ''}")
    lines += ["━━━━━━━━━━━━━━", f"/{word} купить N · /{word} продать N",
              "Влияет на доход и боевую мощь клана ⚔️",
              *(["🛡 Защита дома снижает добычу врагов при проигрыше битвы клана."] if kind == "house" else [])]
    rows, buyable = [], [(i, it) for i, it in cat.items() if i not in own]
    for k in range(0, len(buyable), 2):
        rows.append([(f"{it[1]} {it[0]}", {"cmd": "asset_buy", "kind": kind, "id": i}, "primary") for i, it in buyable[k:k + 2]])
    await c.reply("\n".join(lines), kind, ikb=ikb(rows) if rows else None)


@command("дом", "дома", "house", "houses")
async def h_house(b, c):
    await assets_cmd(b, c, "house")


@command("машина", "машины", "авто", "car", "cars")
async def h_car(b, c):
    await assets_cmd(b, c, "car")


# ═════════════════════════ VIP ═════════════════════════
@command("vip", "вип")
async def h_vip(b, c):
    u, a = c.u, c.args
    if len(a) > 1 and a[0].lower() in ("купить", "buy"):
        days = int(a[1]) if a[1].isdigit() else 0
        if days not in VIP_PRICES:
            return await c.reply("Доступно: " + ", ".join(f"{d} дн." for d in VIP_PRICES))
        if u["vip_until"] >= PERM_TS:
            return await c.reply("⭐ У вас VIP навсегда!")
        if not await b.spend(c.uid, VIP_PRICES[days]):
            return await c.reply(f"❌ Нужно {fm(VIP_PRICES[days])}, у вас {fm(u['money'])}")
        new = max(now(), u["vip_until"]) + days * 86400
        await b.record_spend(c.uid, VIP_PRICES[days], "vip_buy")
        await b.db.x("UPDATE users SET vip_until=? WHERE id=?", (new, c.uid))
        return await c.reply(f"⭐ VIP активен до {dt(new)}. Спасибо!", "vip")
    status = "навсегда" if u["vip_until"] >= PERM_TS else f"до {dt(u['vip_until'])}" if vip(u) else "не активен"
    await c.reply("\n".join([
        f"⭐ VIP · статус: {status}", "━━━━━━━━━━━━━━",
        "✅ +25% ко всему доходу", "✅ Ежедневный бонус ×2", "✅ Смена на работе на 30% короче",
        "✅ Комиссия переводов 2% вместо 5%", "✅ Выше шанс в казино (48%)", "✅ +50 боевой мощи · значок ⭐",
        "━━━━━━━━━━━━━━",
        *(f"/вип купить {d} — {fm(p)} ({d} дн.)" for d, p in VIP_PRICES.items()), DONATE]), "vip")


# ═════════════════════════ Кланы и битвы ═════════════════════════
def clan_cap(cl):
    return 10 + 5 * (cl["lvl"] - 1)


@command("клан", "clan", "кланы")
async def h_clan(b, c):
    u, a = c.u, c.args
    sub = a[0].lower() if a else ""
    rest = c.raw.split(None, 1)[1].strip() if len(a) > 1 else ""
    cl = await b.clan(u["clan_id"]) if u["clan_id"] else None
    cnt = lambda cid: b.db.q1("SELECT COUNT(*) n FROM users WHERE clan_id=?", (cid,))

    async def info(x):
        pw, n = await b.clan_power(x)
        ld = await b.user(x["leader"])
        total = (await cnt(x["id"]))["n"]
        return "\n".join([
            f"🏴 {x['name']} · ур. {x['lvl']}", "━━━━━━━━━━━━━━", f"👑 Лидер: {ln(ld)}",
            f"👥 Бойцы за 7 дней: {n} · всего в клане: {total}/{clan_cap(x)}", f"🏦 Казна: {fm(x['money'])}",
            f"🏆 Рейтинг: {x['rating']} ({x['wins']} побед / {x['losses']} поражений)", f"⚔️ Мощь: {pw}"])

    if sub in ("создать", "create"):
        if cl:
            return await c.reply("Вы уже в клане. Сначала выйдите: /клан выйти")
        if not re.fullmatch(r"[\w \-]{3,20}", rest):
            return await c.reply("Название: 3–20 символов (буквы, цифры, пробел, дефис).\n/клан создать Пчелиный рой")
        if await b.db.q1("SELECT 1 AS x FROM clans WHERE key=?", (rest.lower(),)):
            return await c.reply("❌ Клан с таким названием уже есть.")
        if not await b.spend(c.uid, CLAN_PRICE):
            return await c.reply(f"❌ Создание клана стоит {fm(CLAN_PRICE)}")
        await b.record_spend(c.uid, CLAN_PRICE, "clan_create")
        try:
            r = await b.db.run("INSERT INTO clans(name,key,leader,created) VALUES(?,?,?,?)", (rest, rest.lower(), c.uid, now()))
        except Exception:
            await b.give_money(c.uid, CLAN_PRICE, "clan_create_refund")
            return await c.reply("❌ Не удалось создать клан, деньги возвращены.")
        await b.db.x("UPDATE users SET clan_id=? WHERE id=?", (r.last, c.uid))
        return await c.reply(f"🏴 Клан «{rest}» создан! Вы — лидер.\nПриглашайте друзей: /клан вступить {rest}", "clan")
    if sub in ("инфо", "info", "") and (rest or cl):
        x = await b.db.q1("SELECT * FROM clans WHERE key=?", (rest.lower(),)) if rest else cl
        if not x:
            return await c.reply("❌ Клан не найден.")
        return await c.reply(await info(x) + ("\n\n/клан состав · взнос · улучшить · битва · выйти" if x is cl else ""), "clan")
    if sub in ("вступить", "join"):
        if cl:
            return await c.reply("Вы уже в клане.")
        x = await b.db.q1("SELECT * FROM clans WHERE key=?", (rest.lower(),))
        if not x:
            return await c.reply("❌ Клан не найден. Список: /топ кланы")
        if (await cnt(x["id"]))["n"] >= clan_cap(x):
            return await c.reply("❌ В клане нет мест.")
        await b.db.x("UPDATE users SET clan_id=? WHERE id=?", (x["id"], c.uid))
        extra = await b.grant_ach(c.uid, "clan_join")
        return await c.reply(f"✅ Вы вступили в клан «{x['name']}»!{extra}")
    if not sub or sub in ("инфо", "info"):
        return await c.reply("🏴 КЛАНЫ\n━━━━━━━━━━━━━━\n/клан создать <название> — " + fm(CLAN_PRICE) +
                             "\n/клан вступить <название>\n/клан инфо <название>\n/топ кланы\n\n"
                             "Клан копит казну, растёт в уровне и воюет с другими кланами.", "clan")
    if not cl:
        return await c.reply("❌ Вы не состоите в клане. /клан")
    lead = cl["leader"] == c.uid
    if sub in ("состав", "members"):
        ms = await b.db.q("SELECT id,name,xp FROM users WHERE clan_id=? ORDER BY xp DESC LIMIT 30", (cl["id"],))
        return await c.reply(f"👥 Состав «{cl['name']}»\n" + "\n".join(
            f"{'👑' if m['id'] == cl['leader'] else '•'} {ln(m)} · ур. {lvl_of(m['xp'])}" for m in ms))
    if sub in ("выйти", "leave"):
        if lead:
            if (await cnt(cl["id"]))["n"] > 1:
                return await c.reply("👑 Лидер не может уйти: передайте лидерство (/клан передать @user).")
            await b.db.x("DELETE FROM clans WHERE id=?", (cl["id"],))
        await b.db.x("UPDATE users SET clan_id=0 WHERE id=?", (c.uid,))
        return await c.reply("🚪 Вы покинули клан" + (" (клан распущен)." if lead else "."))
    if sub in ("взнос", "donate"):
        amt = parse_amount(rest, u["money"]) if rest else None
        if not amt:
            return await c.reply("Использование: /клан взнос 50000")
        if not await b.spend(c.uid, amt):
            return await c.reply("❌ Не хватает мёда.")
        await b.record_spend(c.uid, amt, "clan_donate")
        await b.quest_progress(c.uid, "clan_donate")
        await b.db.x("UPDATE clans SET money=money+? WHERE id=?", (amt, cl["id"]))
        return await c.reply(f"🏦 В казну клана внесено {fm(amt)}")
    if sub in ("улучшить", "upgrade", "up"):
        if not lead:
            return await c.reply("👑 Только лидер клана.")
        if cl["lvl"] >= 10:
            return await c.reply("⭐ Клан максимального уровня.")
        cost = 300_000 * cl["lvl"]
        if await b.db.x("UPDATE clans SET money=money-?,lvl=lvl+1 WHERE id=? AND money>=?", (cost, cl["id"], cost)) == 0:
            return await c.reply(f"❌ В казне нужно {fm(cost)} (сейчас {fm(cl['money'])}). Пополнить: /клан взнос")
        return await c.reply(f"⬆️ Клан → ур. {cl['lvl'] + 1}: мест {clan_cap({'lvl': cl['lvl'] + 1})}, "
                             f"мощь +10% за уровень")
    if sub in ("кик", "kick", "передать", "transfer"):
        if not lead:
            return await c.reply("👑 Только лидер клана.")
        tid, _ = await b.target(c, rest)
        t = await b.user(tid) if tid and tid > 0 else None
        if not t or t["clan_id"] != cl["id"] or tid == c.uid:
            return await c.reply("❌ Укажите участника вашего клана (@упоминание).")
        if sub in ("кик", "kick"):
            await b.db.x("UPDATE users SET clan_id=0 WHERE id=?", (tid,))
            return await c.reply(f"🚪 {ln(t)} исключён из клана.")
        await b.db.x("UPDATE clans SET leader=? WHERE id=?", (tid, cl["id"]))
        return await c.reply(f"👑 Новый лидер клана: {ln(t)}")
    if sub in ("битва", "battle", "атака"):
        return await clan_battle(b, c, cl, rest)
    await c.reply("❓ Неизвестная подкоманда. Список: /клан")


async def clan_battle(b, c, me, name):
    if me["leader"] != c.uid:
        return await c.reply("👑 Битву объявляет лидер клана.")
    t = now()
    if me["last_battle"] + 3 * 3600 > t:
        return await c.reply(f"⏳ Бойцы отдыхают: следующая битва через {fdur(me['last_battle'] + 3 * 3600 - t)}")
    foe = await b.db.q1("SELECT * FROM clans WHERE key=?", (name.lower(),)) if name else None
    if not foe or foe["id"] == me["id"]:
        return await c.reply("⚔️ Использование: /клан битва <название чужого клана>")
    if foe["shield_until"] > t:
        return await c.reply(f"🛡 Клан под защитой ещё {fdur(foe['shield_until'] - t)}")
    (pa, na), (pd, nd) = await b.clan_power(me), await b.clan_power(foe)
    if na < 2 or nd < 1:
        return await c.reply("❌ Для битвы в вашем клане нужно минимум 2 активных бойца (заходили за 7 дней), "
                             "а у соперника — минимум 1.")
    ra, rd = pa * random.uniform(0.85, 1.15), pd * random.uniform(0.85, 1.15) * 1.05  # у защитника бонус 5%
    win = ra > rd
    w, l = (me, foe) if win else (foe, me)
    exp = 1 / (1 + 10 ** ((l["rating"] - w["rating"]) / 400))
    delta = max(8, int(32 * (1 - exp)))
    foe_def = await b.clan_defense(foe["id"])  # защита домов реально снижает потери казны
    loot = min(int(l["money"] * 0.08 * (max(0.5, 1 - foe_def / 5000) if foe_def else 1.0)), 3_000_000)
    await b.db.x("UPDATE clans SET money=money+?,rating=rating+?,wins=wins+1 WHERE id=?", (loot, delta, w["id"]))
    await b.db.x("UPDATE clans SET money=money-?,rating=MAX(0,rating-?),losses=losses+1 WHERE id=?",
                 (loot, delta, l["id"]))
    await b.db.x("UPDATE clans SET last_battle=? WHERE id=?", (t, me["id"]))
    await b.db.x("UPDATE clans SET shield_until=? WHERE id=?", (t + 7200, foe["id"]))
    for m in await b.db.q("SELECT id FROM users WHERE clan_id=?", (w["id"],)):
        await b.give_money(m["id"], 3000, "clan_battle_win")
        await b.db.x("UPDATE users SET xp=xp+25 WHERE id=?", (m["id"],))
    ach_extra = await b.grant_ach(w["leader"], "clan_win")
    if foe["leader"] != c.uid:  # защитники узнают о нападении в личку, а не постфактум из слухов
        res = f"вы победили и забрали {fm(loot)} из нашей казны" if win else f"мы отбили атаку и взяли {fm(loot)} из казны «{me['name']}»"
        await b.send(foe["leader"], f"⚔️ Битва кланов: «{me['name']}» атаковал «{foe['name']}» — {res}. "
                                    f"🛡 Щит клана на 2 часа. Подробности: /клан инфо {foe['name']}", "battle")
    lines = [
        "⚔️ БИТВА КЛАНОВ", "━━━━━━━━━━━━━━",
        f"🏴 {me['name']} (мощь {pa}) 🆚 🏴 {foe['name']} (мощь {pd})",
        f"🎲 С учётом удачи: {int(ra)} : {int(rd)}", f"🏆 Победил клан «{w['name']}»!",
        f"💰 Добыча из казны: {fm(loot)} · рейтинг ±{delta}"]
    if foe_def:
        lines.append(f"🛡 Защита домов соперника ({foe_def}) снизила добычу")
    lines.append(f"🎁 Каждому бойцу победителей: +{fm(3000)} и +25 xp")
    await c.reply("\n".join(lines) + ach_extra, "battle")



# ═════════════════════════ Админ-панель ═════════════════════════
AHELP = [
    ("ban", "/ban 30d @user «причина» — бан в боте + кик из всех бесед (без срока — навсегда)"),
    ("ban", "/unban @user — снять бан"),
    ("kick", "/kick @user «причина» — кик из беседы (в ЛС: /kick <№беседы> @user)"),
    ("kick", "/chats — беседы бота и их номера"),
    ("mute", "/mute @user 30m «причина» — мут (сообщения удаляются), 2h, 1d…"),
    ("mute", "/unmute @user — снять мут"),
    ("givevip", "/givevip @user 30d — выдать VIP (perm — навсегда)"),
    ("givevip", "/takevip @user — снять VIP"),
    ("givemoney", "/givemoney @user 50000 — выдать мёд (5к, 2кк…)"),
    ("givemoney", "/takemoney @user 1000 — забрать мёд"),
    ("stats", "/stats — статистика бота"),
    ("broadcast", "/broadcast текст — превью и подтверждение кнопкой, затем рассылка во все беседы и в лички"),
    ("log", "/alog — последние действия админов"),
    ("reports", "/репорты — открытые репорты · /принять N — взять репорт · /ответ «текст» — ответить (один ответ, репорт закрывается)"),
    ("clothes", "/newcloth <тип> <название> — создать одежду (аксессуар, футболка, штаны, кроссовки) · /clothlist · /delcloth N"),
    ("clothes", "/giveclothes <вещь|сет N> <@user | всем | подписчикам | лайки ссылка> — выдать одежду"),
    ("clothes", "/сет создать|добавить|убрать|удалить|список — сеты одежды"),
    ("clothes", "/shopadd <N|сет N> <цена> [кол-во, 0 = без ограничений] · /shopdel <N|сет N> — магазин одежды"),
]
OWNER_HELP = [
    "/фототест — проверить, загружаются ли картинки в ВК (покажет причину, если нет)",
    "/fixposts [N] — приписка «За лайк и комментарий ты получишь награду🤫» ко всем постам (новые — автоматически, старые при первом запуске — тоже, N — только первые N)",
    "/roles — роли и права", "/newrole <имя> <права через запятую|all> — создать роль",
    "/roleperm <роль> +ban -mute — изменить права роли", "/delrole <роль> — удалить роль",
    "/setadmin @user <роль> — назначить админа бота", "/deladmin @user — снять админку", "/admins — список админов",
    "/сезон · /сезон инфо — текущий сезон",
    "/сезон начать — ТОЛЬКО ВЛАДЕЛЕЦ: новый сезон, сброс всех аккаунтов/бизнесов/кланов (уровень сохраняется), оповещение во все чаты и лички",
    "/админ фракция создать|удалить|список|лидер|права|инфо — фракции и права рангов (только владелец)",
]


@command("ahelp", "админпомощь")
async def h_ahelp(b, c):
    lines = [t for p, t in AHELP if b.can(c.uid, p)]
    if not lines and c.uid != OWNER:
        return await c.reply("⛔ Недостаточно прав.")
    out = ["🛡 КОМАНДЫ АДМИНА", "━━━━━━━━━━━━━━", *lines]
    if c.uid == OWNER:
        out += ["", "👑 Владелец:", *OWNER_HELP, "", "Права: " + ", ".join(PERMS)]
    await c.reply("\n".join(out))


@command("ban", "бан")
async def h_ban(b, c):
    if not await b.need(c, "ban"):
        return
    r = await b.punish_args(c)
    if not r:
        return
    tid, dur, reason = r
    dur = -1 if dur is None else dur
    u = await b.user(tid)
    await b.db.x("UPDATE users SET ban_until=?,ban_reason=? WHERE id=?", (until_ts(dur), reason, tid))
    await b.log_a(c.uid, "ban", tid, f"{fd(dur)} · {reason}")
    n = await b.kick_everywhere(tid)
    await c.reply(f"🔨 {ln(u)} забанен ({fd(dur)}).\n📝 Причина: {reason}\n🚪 Исключён из бесед: {n}")


@command("unban", "разбан")
async def h_unban(b, c):
    if not await b.need(c, "ban"):
        return
    tid, _ = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите пользователя.")
    u = await b.user(tid)
    await b.db.x("UPDATE users SET ban_until=0,ban_reason='' WHERE id=?", (tid,))
    await b.log_a(c.uid, "unban", tid)
    await c.reply(f"✅ {ln(u)} разбанен.")


@command("mute", "мут")
async def h_mute(b, c):
    if not await b.need(c, "mute"):
        return
    r = await b.punish_args(c)
    if not r:
        return
    tid, dur, reason = r
    dur = 1800 if dur is None else dur
    u = await b.user(tid)
    await b.db.x("UPDATE users SET mute_until=?,mute_reason=? WHERE id=?", (until_ts(dur), reason, tid))
    await b.log_a(c.uid, "mute", tid, f"{fd(dur)} · {reason}")
    await c.reply(f"🔇 {ln(u)} в муте ({fd(dur)}).\n📝 Причина: {reason}\n"
                  f"ℹ️ Сообщения удаляются, если бот — админ беседы.")


@command("unmute", "размут")
async def h_unmute(b, c):
    if not await b.need(c, "mute"):
        return
    tid, _ = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите пользователя.")
    u = await b.user(tid)
    await b.db.x("UPDATE users SET mute_until=0,mute_reason='' WHERE id=?", (tid,))
    await b.log_a(c.uid, "unmute", tid)
    await c.reply(f"🔊 С {ln(u)} снят мут.")


@command("kick", "кик")
async def h_kick(b, c):
    if not await b.need(c, "kick"):
        return
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите пользователя: /kick @user «причина»")
    if b.protected(c, tid):
        return await c.reply("🛡 Нельзя применить к администратору.")
    tk, peer = rest.split(), c.peer if c.chat else None
    if tk and tk[0].isdigit() and int(tk[0]) < 10 ** 6:
        peer = 2_000_000_000 + int(tk.pop(0))
    if not peer:
        return await c.reply("В личке укажите номер беседы: /kick 12 @user. Список бесед: /chats")
    reason = " ".join(tk).strip(" «»\"'") or "не указана"
    err = await b.kick(peer, tid)
    if err == 0:
        await b.log_a(c.uid, "kick", tid, f"беседа {peer - 2_000_000_000} · {reason}")
        return await c.reply(f"👢 {ln(await b.user(tid))} исключён из беседы.\n📝 Причина: {reason}")
    why = {15: "у бота нет прав администратора в этой беседе", 935: "пользователя нет в беседе",
           917: "бот не состоит в этой беседе"}.get(err, f"ошибка VK {err}")
    await c.reply(f"❌ Не удалось: {why}.\nℹ️ Админом беседы должен быть бот — вам права в беседе не нужны.")


@command("chats", "беседы")
async def h_chats(b, c):
    if not await b.need(c, "kick"):
        return
    rows = await b.db.q("SELECT * FROM chats ORDER BY seen DESC LIMIT 40")
    await c.reply("💬 Беседы бота (номер — название):\n" + (
        "\n".join(f"{r['peer_id'] - 2_000_000_000} — {r['title'] or 'без названия'}" for r in rows) or "Пока пусто."))


@command("givevip", "выдатьвип")
async def h_givevip(b, c):
    if not await b.need(c, "givevip"):
        return
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Использование: /givevip @user 30d")
    tk = rest.split()
    dur = parse_dur(tk[0]) if tk else None
    dur = 30 * 86400 if dur is None else dur
    u = await b.user(tid)
    new = PERM_TS if dur < 0 or u["vip_until"] >= PERM_TS else max(now(), u["vip_until"]) + dur
    await b.db.x("UPDATE users SET vip_until=? WHERE id=?", (new, tid))
    await b.log_a(c.uid, "givevip", tid, fd(dur))
    await c.reply(f"⭐ {ln(u)} получил VIP ({fd(dur)}). Действует: {funtil(new)}")
    await b.send(tid, f"⭐ Вам выдан VIP на {fd(dur)}! Подробности: /вип")


@command("takevip", "снятьвип")
async def h_takevip(b, c):
    if not await b.need(c, "givevip"):
        return
    tid, _ = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Использование: /takevip @user")
    await b.db.x("UPDATE users SET vip_until=0 WHERE id=?", (tid,))
    await b.log_a(c.uid, "takevip", tid)
    await c.reply(f"✅ VIP у {ln(await b.user(tid))} снят.")


@command("givemoney", "выдатьденьги", "takemoney", "забратьденьги")
async def h_money(b, c):
    take = c.cmd in ("takemoney", "забратьденьги")
    if not await b.need(c, "givemoney"):
        return
    tid, rest = await b.target(c)
    tk = rest.split()
    amt = parse_amount(tk[0]) if tk else None
    if not tid or tid <= 0 or not amt:
        return await c.reply(f"❗ Использование: /{c.cmd} @user 50000")
    u = await b.user(tid)
    if take:
        actual = min(amt, u["money"])
        await b.db.x("UPDATE users SET money=MAX(0,money-?) WHERE id=?", (amt, tid))
        if actual:
            await b.ledger(tid, -actual, "admin_take")
    else:
        await b.db.x("UPDATE users SET money=MIN(money+?,?) WHERE id=?", (amt, 10 ** 15, tid))
        await b.ledger(tid, amt, "admin_give")
    await b.log_a(c.uid, c.cmd, tid, str(amt))
    await c.reply(f"{'💸 Списано' if take else '💰 Выдано'} {fm(amt)} · {ln(u)}\n"
                  f"Баланс: {fm(await b.balance(tid))}")
    if not take:
        await b.send(tid, f"💰 Вам начислено {fm(amt)}!")


@command("stats", "статистика")
async def h_stats(b, c):
    if not await b.need(c, "stats"):
        return
    t = now()
    r = await b.db.q1("SELECT COUNT(*) n, COALESCE(SUM(money),0) m, COALESCE(SUM(vip_until>?),0) v, "
                      "COALESCE(SUM(ban_until>?),0) bn FROM users", (t, t))
    cl = (await b.db.q1("SELECT COUNT(*) n FROM clans"))["n"]
    pz = (await b.db.q1("SELECT COALESCE(SUM(prestige),0) n FROM users"))["n"]
    await c.reply(f"📊 СТАТИСТИКА\n👥 Игроков: {r['n']}\n⭐ VIP: {r['v']} · 🔨 В бане: {r['bn']}\n"
                  f"🏴 Кланов: {cl} · 💬 Бесед: {len(b.chats)}\n💰 Мёда в игре: {fm(r['m'])}\n"
                  f"🛡 Админов: {len(b.admins) + 1} · ⭐ Престиж-звёзд всего: {pz}\n⏱ Аптайм: {fdur(time.time() - b.t0)}")


async def do_broadcast(b, admin, text):
    """Рассылка во все беседы, где состоит бот, и в лички всем, кто боту писал (started=1)."""
    sent_chats = sent_pm = failed = 0
    for peer in sorted(b.chats):
        if await b.send(peer, f"📢 {text}"):
            sent_chats += 1
        else:
            failed += 1
        await asyncio.sleep(0.12)
    for r in await b.db.q("SELECT id FROM users WHERE started=1 ORDER BY id"):
        if await b.send(r["id"], f"📢 {text}"):
            sent_pm += 1
        else:
            failed += 1
        await asyncio.sleep(0.25)  # бережём лимиты ВК на отправку в лички
    await b.log_a(admin, "broadcast", 0, f"беседы {sent_chats}, лички {sent_pm}, не дошло {failed}: {text[:120]}")
    await b.send(admin, f"✅ Рассылка готова: беседы — {sent_chats}, лички — {sent_pm}, не дошло — {failed}.")


@command("broadcast", "рассылка")
async def h_broadcast(b, c):
    if not await b.need(c, "broadcast"):
        return
    if not c.raw:
        return await c.reply("Использование: /broadcast текст — сначала покажу превью, отправка по кнопке")
    token = secrets.token_hex(6)
    b.pending_broadcast[token] = (c.uid, c.raw, now())
    n_pm = (await b.db.q1("SELECT COUNT(*) n FROM users WHERE started=1"))["n"]
    kb = ikb([[("📢 Отправить", {"cmd": "bc", "token": token, "ok": 1}, "positive"),
               ("❌ Отмена", {"cmd": "bc", "token": token}, "negative")]])
    await c.reply(f"📢 Рассылка во все чаты: беседы — {len(b.chats)}, лички (кто писал боту) — {n_pm}\n"
                  f"━━━━━━━━━━━━━━\n{c.raw}\n"
                  f"━━━━━━━━━━━━━━\nНажмите «Отправить» — действие нельзя будет отменить.", ikb=kb)


# ── Сезоны ──
SEASON_WIPE_TABLES = ("biz", "assets", "pch_inventory", "pch_worn", "rewards", "pch_ledger",
                      "pch_ach", "pch_quests", "pch_duels", "pch_durak_games",
                      "pch_durak_players", "pch_durak_rooms", "clans",
                      "pch_arrests", "pch_wanted", "pch_faction_invites", "pch_faction_rank_perms",
                      "pch_faction_members", "pch_factions")


async def season_current(b):
    """Текущий сезон: последняя строка pch_seasons; если таблицы ещё нет записей — сезон 1."""
    row = await b.db.q1("SELECT id,started_by,started_at FROM pch_seasons ORDER BY id DESC LIMIT 1")
    if row:
        return int(row["id"] or 1), int(row["started_by"] or 0), int(row["started_at"] or 0)
    return 1, 0, 0


async def season_info_text(b):
    n, by, ts = await season_current(b)
    users_n = (await b.db.q1("SELECT COUNT(*) n FROM users"))["n"]
    pm_n = (await b.db.q1("SELECT COUNT(*) n FROM users WHERE started=1"))["n"]
    chat_peers = set(getattr(b, "chats", set()) or set())
    chat_peers.update(r["peer_id"] for r in await b.db.q("SELECT peer_id FROM chats"))
    lines = [f"🗓 СЕЗОН {n}", "━━━━━━━━━━━━━━",
             f"📅 Начался: {dt(ts)[:16] if ts else 'исторический первый сезон'}",
             f"👥 Игроков: {users_n} · 💬 Бесед: {len(chat_peers)} · 📨 Личек для оповещения: {pm_n}"]
    if by:
        try:
            u = await b.user(by)
            lines.append(f"🚀 Запустил: {u['name'] or f'id{by}'}")
        except Exception:
            lines.append(f"🚀 Запустил: id{by}")
    lines += ["",
              f"В новом сезоне обнуляются деньги (снова {fm(START_MONEY)}), бизнесы, имущество, одежда, "
              "VIP, престиж, кланы, дуэли, задания, достижения и история. Уровень игрока (опыт) сохраняется."]
    return "\n".join(lines)


async def season_start_reset(b, owner_id):
    """Запускает следующий сезон: полный сброс аккаунтов/бизнесов/кланов, кроме уровня (xp)."""
    lock = getattr(b, "season_lock", None)
    if lock is None:
        lock = b.season_lock = asyncio.Lock()
    async with lock:
        cur, _, _ = await season_current(b)
        n = cur + 1
        # xp НЕ трогаем — уровень игрока сохраняется. started тоже сохраняем, иначе
        # оповещение о новом сезоне не дойдёт в лички. Баны/муты — не игровая прогрессия, их не сбрасываем.
        await b.db.x(
            "UPDATE users SET money=?, vip_until=0, last_bonus=0, streak=0, last_work=0, "
            "clan_id=0, ref_by=0, refs=0, prestige=0, ref_paid=0, last_duel=0, jail_until=0, jail_reason=''", (START_MONEY,))
        for t in SEASON_WIPE_TABLES:
            await b.db.x(f"DELETE FROM {t}")
        notified = getattr(b, "notified", None)
        if notified is not None:
            notified.clear()
        await b.db.x("INSERT OR REPLACE INTO pch_seasons(id,started_by,started_at) VALUES(?,?,?)",
                     (n, owner_id, now()))
        await b.log_a(owner_id, "season_start", 0, f"сезон {n}")
        return n


async def season_announce(b, n):
    """«Сезон N начался!» — во все известные беседы и в лички всем, кто запускал бота."""
    text = (f"🎉 Сезон {n} начался!\n"
            "Все аккаунты, бизнесы и кланы сброшены. Уровень каждого игрока сохранён.")
    sent_chats = sent_pm = failed = 0
    peers = set(getattr(b, "chats", set()) or set())
    try:
        peers.update(r["peer_id"] for r in await b.db.q("SELECT peer_id FROM chats"))
    except Exception:
        pass
    for peer in sorted(peers):
        if await b.send(peer, text):
            sent_chats += 1
        else:
            failed += 1
        await asyncio.sleep(0.12)
    for r in await b.db.q("SELECT id FROM users WHERE started=1 ORDER BY id"):
        if await b.send(r["id"], text):
            sent_pm += 1
        else:
            failed += 1
        await asyncio.sleep(0.25)  # бережём лимиты ВК на отправку в лички
    return sent_chats, sent_pm, failed


@command("сезон", "season", "seasons")
async def h_season(b, c):
    sub = c.args[0].lower() if c.args else ""
    if sub in ("начать", "старт", "start", "new", "новый", "запустить"):
        if not await b.owner_only(c):
            return
        n = await season_start_reset(b, c.uid)
        b.spawn(season_announce(b, n))
        return await c.reply(f"✅ Сезон {n} начался! Все аккаунты, бизнесы и кланы сброшены, "
                             f"уровень игроков сохранён. Оповещение «Сезон {n} начался!» уходит во все чаты и лички.")
    if sub in ("", "инфо", "info", "статус", "текущий"):
        text = await season_info_text(b)
        if c.uid == OWNER:
            kb = ikb([[("🚀 Начать новый сезон", {"cmd": "season", "act": "start"}, "negative")]])
            text += "\n\n👑 Владелец: кнопка ниже или /сезон начать — полный сброс сезона."
            return await c.reply(text, ikb=kb)
        return await c.reply(text)
    if sub == "помощь":
        return await c.reply("🗓 СЕЗОНЫ\n"
                             "/сезон — текущий сезон\n"
                             "/сезон инфо — подробно о сезоне\n"
                             "/сезон начать — только владелец: запустить новый сезон, "
                             "сбросить всех (уровень сохраняется) и оповестить все чаты и лички")
    return await c.reply("Использование: /сезон · /сезон инфо · /сезон начать (только владелец)")



# ── РП: фракции, полиция, розыск, арест, тюрьма ──
FACTION_DIRS = {
    "police": "Правоохранительные органы",
    "gov": "Правительство",
    "health": "Здравоохранение",
    "news": "Новостная программа",
}
FACTION_DIR_ALIASES = {
    "police": ("правоохранительные органы", "правоохранительные", "полиция", "полицейский", "менты", "правоохранитель"),
    "gov": ("правительство", "государство", "госорганы", "гос органы"),
    "health": ("здравоохранение", "медицина", "медицинская", "больница", "здоровье"),
    "news": ("новостная программа", "новостная", "новости", "сми", "пресса"),
}
FACTION_RANK_TITLES = {
    "police": ("Кадет", "Рядовой", "Ефрейтор", "Сержант", "Старшина", "Лейтенант", "Старший лейтенант", "Капитан", "Майор", "Полковник", "Лидер"),
    "gov": ("Стажёр", "Чиновник", "Специалист", "Эксперт", "Советник", "Начальник отдела", "Директор департамента", "Заместитель министра", "Министр", "Премьер-министр", "Лидер"),
    "health": ("Студент", "Санитар", "Фельдшер", "Врач-интерн", "Врач", "Старший врач", "Заведующий отделением", "Зам. главврача", "Главврач", "Профессор медицины", "Лидер"),
    "news": ("Стажёр", "Репортёр", "Корреспондент", "Журналист", "Редактор", "Ведущий", "Главный редактор", "Директор новостей", "Медиаменеджер", "Генеральный продюсер", "Лидер"),
}
FACTION_PERMS = ("invite", "uninvite", "rank", "gov", "su", "arrest", "wanted",
                 "decree", "tax", "amnesty", "fine", "release", "unwanted", "news")
FACTION_PERM_ALIASES = {
    "invite": "invite", "приглашать": "invite", "приглашение": "invite", "пригласить": "invite",
    "uninvite": "uninvite", "выгонять": "uninvite", "исключать": "uninvite", "выгнать": "uninvite",
    "rank": "rank", "ранг": "rank", "ранги": "rank",
    "gov": "gov", "гос": "gov", "говорить": "gov", "новости": "gov",
    "su": "su", "розыск": "su", "выдатьрозыск": "su",
    "arrest": "arrest", "арест": "arrest", "задерживать": "arrest", "задержать": "arrest",
    "wanted": "wanted", "планшет": "wanted", "список": "wanted",
    "decree": "decree", "указ": "decree", "указы": "decree",
    "tax": "tax", "налог": "tax", "налоги": "tax", "финансы": "tax",
    "amnesty": "amnesty", "амнистия": "amnesty",
    "fine": "fine", "штраф": "fine", "штрафовать": "fine",
    "release": "release", "освободить": "release", "выпустить": "release",
    "unwanted": "unwanted", "снятьрозыск": "unwanted",
    "news": "news", "новость": "news", "эфир": "news",
}
JAIL_ALLOWED_COMMANDS = {"help", "помощь", "start", "старт", "меню", "menu", "команды",
                         "profile", "профиль", "проф", "я", "balance", "баланс", "бал",
                         "сезон", "season", "seasons"}


def _clean_phrase(text):
    return re.sub(r"\s+", " ", (text or "")).strip(" \t\r\n«»\"'·,")


def faction_dir_from_text(text):
    """Ищет направление фракции в тексте; возвращает (ключ, алиас, позиция) или (None,'','')"""
    low = (text or "").lower()
    best, best_len, best_alias, best_pos = None, -1, "", -1
    for key, aliases in FACTION_DIR_ALIASES.items():
        for a in aliases:
            i = low.find(a)
            if i >= 0 and len(a) > best_len:
                best, best_len, best_alias, best_pos = key, len(a), a, i
    return best, best_alias, best_pos


def faction_rank_title(direction, rank):
    titles = FACTION_RANK_TITLES.get(direction) or FACTION_RANK_TITLES["gov"]
    return titles[max(0, min(10, int(rank or 0)))]


async def _fac_names(b, uids):
    names, lns = {}, {}
    for uid in dict.fromkeys(u for u in uids if u and u > 0):
        u = await b.user(uid)
        names[uid] = u["name"] or f"id{uid}"
        lns[uid] = ln(u)
    return names, lns


async def faction_by_query(b, q):
    q = _clean_phrase(q)
    if not q:
        return None
    if q.isdigit():
        return await b.db.q1("SELECT * FROM pch_factions WHERE id=?", (int(q),))
    rows = await b.db.q("SELECT * FROM pch_factions")
    for r in rows:
        if (r["name"] or "").lower() == q.lower():
            return r
    matches = [r for r in rows if q.lower() in (r["name"] or "").lower()]
    return matches[0] if len(matches) == 1 else None


async def faction_member(b, fid, uid):
    return await b.db.q1("SELECT * FROM pch_faction_members WHERE faction_id=? AND user_id=?", (fid, uid))


async def faction_of(b, uid):
    return await b.db.q1(
        "SELECT f.*, m.rank AS member_rank, m.joined AS member_joined FROM pch_faction_members m "
        "JOIN pch_factions f ON f.id=m.faction_id WHERE m.user_id=?", (uid,))


def _member_dict(fac, uid):
    return {"user_id": uid, "faction_id": fac["id"], "rank": int(fac.get("member_rank") or 0)}


def faction_perm_default(faction, rank, perm):
    rank = int(rank or 0)
    direction = faction["direction"] if faction else ""
    if direction == "police" and perm in ("su", "arrest", "wanted"):
        return rank >= 5
    if direction == "police" and perm == "fine":
        return rank >= 3
    if direction == "police" and perm == "unwanted":
        return rank >= 7
    if direction == "police" and perm == "release":
        return rank >= 8
    if direction == "gov" and perm in ("decree", "tax", "amnesty"):
        return rank >= 10
    if direction == "news" and perm == "news":
        return rank >= 5
    if perm in ("invite", "uninvite", "rank", "gov"):
        return rank >= 10
    return False


async def faction_has_perm(b, faction, member, perm):
    if not faction or not member:
        return False
    row = await b.db.q1(
        "SELECT allowed FROM pch_faction_rank_perms WHERE faction_id=? AND rank=? AND perm=?",
        (faction["id"], int(member["rank"] or 0), perm))
    if row:
        return bool(row["allowed"])
    return faction_perm_default(faction, int(member["rank"] or 0), perm)


async def faction_resolve_for_owner(b, direction=None, query=""):
    """Фракция для команд владельца вне его членства: по запросу, иначе по направлению
    (сначала та, где владелец лидер), иначе единственная подходящая."""
    if query:
        fac = await faction_by_query(b, query)
        if fac:
            return fac
    facs = await b.db.q("SELECT * FROM pch_factions ORDER BY id")
    if not facs:
        return None
    if direction:
        cand = [f for f in facs if f["direction"] == direction]
        if not cand:
            return None
        owned = [f for f in cand if f["leader_id"] == OWNER]
        return owned[0] if owned else cand[0]
    owned = [f for f in facs if f["leader_id"] == OWNER]
    if len(owned) == 1:
        return owned[0]
    return facs[0] if len(facs) == 1 else None


async def faction_actor(b, uid, perm=None, direction=None, query=""):
    """(фракция, участник, есть_право). Владелец может действовать от любой фракции,
    даже не состоя в ней; его права не ограничиваются настройками рангов."""
    if uid == OWNER:
        if query:
            qfac = await faction_by_query(b, query)
            if not qfac:
                return None, None, False
            return qfac, {"user_id": uid, "faction_id": qfac["id"], "rank": 10}, True
        fac = await faction_of(b, uid)
        if fac and (direction is None or fac["direction"] == direction):
            return fac, _member_dict(fac, uid), True
        resolved = await faction_resolve_for_owner(b, direction)
        if resolved:
            return resolved, {"user_id": uid, "faction_id": resolved["id"], "rank": 10}, True
        if fac:
            return fac, _member_dict(fac, uid), True
        return None, None, False
    fac = await faction_of(b, uid)
    if not fac:
        return None, None, False
    mem = _member_dict(fac, uid)
    if perm is None:
        return fac, mem, True
    return fac, mem, await faction_has_perm(b, fac, mem, perm)


async def faction_set_perm(b, fid, rank, perm, allowed):
    if allowed is None:
        await b.db.x("DELETE FROM pch_faction_rank_perms WHERE faction_id=? AND rank=? AND perm=?",
                     (fid, rank, perm))
    else:
        await b.db.x("INSERT OR REPLACE INTO pch_faction_rank_perms(faction_id,rank,perm,allowed) VALUES(?,?,?,?)",
                     (fid, rank, perm, 1 if allowed else 0))


async def faction_appoint_leader(b, fac, tid):
    """Владелец назначает лидера (rank=10): прошлый лидер становится rank=9, человек добавляется во фракцию."""
    fid = fac["id"]
    await b.db.x("UPDATE pch_faction_members SET rank=9 WHERE faction_id=? AND rank>=10 AND user_id!=?", (fid, tid))
    await b.db.x("DELETE FROM pch_faction_members WHERE user_id=?", (tid,))
    await b.db.x("INSERT INTO pch_faction_members(user_id,faction_id,rank,joined) VALUES(?,?,10,?)",
                 (tid, fid, now()))
    await b.db.x("UPDATE pch_factions SET leader_id=?,updated=? WHERE id=?", (tid, now(), fid))


async def faction_info_text(b, fac):
    members = await b.db.q(
        "SELECT m.user_id,m.rank,u.name FROM pch_faction_members m LEFT JOIN users u ON u.id=m.user_id "
        "WHERE m.faction_id=? ORDER BY m.rank DESC,u.name", (fac["id"],))
    names, _ = await _fac_names(b, [fac["leader_id"]]) if fac.get("leader_id") else ({}, {})
    lines = [f"🛡 ФРАКЦИЯ «{fac['name']}» · #{fac['id']}", "━━━━━━━━━━━━━━",
             f"🧭 Направление: {FACTION_DIRS.get(fac['direction'], fac['direction'])}",
             f"👑 Лидер: {names.get(fac['leader_id'], '—')} · 👥 Участников: {len(members)}",
             f"📅 Создана: {dt(fac['created'])[:10] if fac.get('created') else '—'}",
             f"💰 Казна фракции: {fm(fac.get('money') or 0)}" + (f" · 🏛 Налог: {fac.get('tax_rate') or 0}%" if fac.get("direction") == "gov" else ""), "",
             "Состав (ранг 10 — лидер):"]
    for m in members[:40]:
        r = int(m["rank"] or 0)
        lines.append(f"• {ln({'id': m['user_id'], 'name': m['name'] or ''})} — {r} · "
                     f"{faction_rank_title(fac['direction'], r)}{' 👑' if r >= 10 else ''}")
    if len(members) > 40:
        lines.append(f"… и ещё {len(members) - 40}")
    return "\n".join(lines)


async def faction_invite_respond(b, iid, uid, accept):
    inv = await b.db.q1("SELECT * FROM pch_faction_invites WHERE id=?", (iid,))
    if not inv:
        return "❌ Приглашение во фракцию не найдено."
    if inv["user_id"] != uid:
        return "❌ Это приглашение не для вас."
    if inv["status"] != "pending":
        return "❌ Приглашение уже обработано."
    fac = await b.db.q1("SELECT * FROM pch_factions WHERE id=?", (inv["faction_id"],))
    if not fac:
        await b.db.x("UPDATE pch_faction_invites SET status='declined' WHERE id=?", (iid,))
        return "❌ Эта фракция больше не существует."
    if not accept:
        await b.db.x("UPDATE pch_faction_invites SET status='declined' WHERE id=?", (iid,))
        return f"❌ Вы отклонили приглашение во фракцию «{fac['name']}»."
    if await faction_of(b, uid):
        await b.db.x("UPDATE pch_faction_invites SET status='declined' WHERE id=?", (iid,))
        return "❌ Вы уже состоите во фракции и не можете принять ещё одно приглашение."
    await b.db.x("DELETE FROM pch_faction_members WHERE user_id=?", (uid,))
    await b.db.x("INSERT INTO pch_faction_members(user_id,faction_id,rank,joined) VALUES(?,?,0,?)",
                 (uid, fac["id"], now()))
    await b.db.x("UPDATE pch_faction_invites SET status='accepted' WHERE id=?", (iid,))
    return (f"✅ Вы вступили во фракцию «{fac['name']}» ({FACTION_DIRS.get(fac['direction'], '')}).\n"
            f"Ваш ранг: 0 · {faction_rank_title(fac['direction'], 0)}. Команды фракции — /фракция")


async def gov_broadcast(b, text, img_data=None):
    """Государственные новости: во все беседы и в лички всем, кто запускал бота."""
    sent_chats = sent_pm = failed = 0
    peers = set(getattr(b, "chats", set()) or set())
    try:
        peers.update(r["peer_id"] for r in await b.db.q("SELECT peer_id FROM chats"))
    except Exception:
        pass
    for peer in sorted(peers):
        if await b.send(peer, text, img_data=img_data):
            sent_chats += 1
        else:
            failed += 1
        await asyncio.sleep(0.12)
    for r in await b.db.q("SELECT id FROM users WHERE started=1 ORDER BY id"):
        if await b.send(r["id"], text, img_data=img_data):
            sent_pm += 1
        else:
            failed += 1
        await asyncio.sleep(0.25)
    return sent_chats, sent_pm, failed


# ── картинки планшета и розыска (Pillow) ──
def _pil_text_w(draw, text, font):
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0]


def _pil_trunc(draw, text, font, width):
    text = (text or "").replace("\n", " ")
    if _pil_text_w(draw, text, font) <= width:
        return text
    while text and _pil_text_w(draw, text + "…", font) > width:
        text = text[:-1]
    return text + "…"


def _pil_wrap(draw, text, font, width):
    words = (text or "").replace("\n", " ").split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if not cur or _pil_text_w(draw, test, font) <= width:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or ["—"]


def _draw_star(draw, cx, cy, r, filled):
    import math
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    if filled:
        draw.polygon(pts, fill=(245, 190, 40), outline=(255, 230, 150))
    else:
        draw.polygon(pts, outline=(120, 130, 160))


def _draw_stars(draw, x, y, stars, r=30, gap=78):
    for i in range(5):
        _draw_star(draw, x + i * gap, y, r, i < int(stars or 0))


def wanted_card_image(name, stars, reason, issuer, faction_name):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1000, 560), (16, 20, 36))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 1000, 96], fill=(150, 25, 35))
        draw.text((28, 20), "WANTED", font=_pil_font(52, True), fill=(255, 255, 255))
        draw.text((700, 32), "РОЗЫСК", font=_pil_font(38, True), fill=(255, 220, 140))
        draw.text((28, 118), "ПРЕСТУПНИК", font=_pil_font(22, True), fill=(140, 160, 200))
        draw.text((28, 148), _pil_trunc(draw, name or "—", _pil_font(40, True), 900),
                  font=_pil_font(40, True), fill=(255, 255, 255))
        _draw_stars(draw, 70, 250, stars)
        draw.text((520, 222), f"{stars}/5 звёзд", font=_pil_font(34, True), fill=(245, 190, 40))
        draw.text((28, 318), "Причина:", font=_pil_font(24, True), fill=(140, 160, 200))
        yy = 352
        for line in _pil_wrap(draw, reason or "без причины", _pil_font(26), 920)[:4]:
            draw.text((28, yy), line, font=_pil_font(26), fill=(230, 236, 255))
            yy += 34
        draw.text((28, 500), f"Выдал: {_pil_trunc(draw, issuer or '—', _pil_font(20), 420)} · "
                             f"{_pil_trunc(draw, faction_name or '', _pil_font(20), 420)} · {dt(now())[:16]}",
                  font=_pil_font(20), fill=(150, 165, 200))
        draw.rounded_rectangle([8, 8, 992, 552], radius=18, outline=(150, 25, 35), width=4)
        buf = BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception as e:
        log.warning("карточка розыска: %s", e)
        return None


def wanted_tablet_image(rows, faction_name):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1100, 720), (13, 18, 32))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 1100, 104], fill=(90, 20, 40))
        draw.text((28, 18), "ПЛАНШЕТ РОЗЫСКА", font=_pil_font(42, True), fill=(255, 255, 255))
        draw.text((28, 70), _pil_trunc(draw, faction_name or "Правоохранительные органы", _pil_font(22), 900),
                  font=_pil_font(22), fill=(255, 210, 160))
        headers = ((28, "№"), (84, "Преступник"), (420, "Розыск"), (560, "Причина"), (936, "Статус"))
        for x, t in headers:
            draw.text((x, 124), t, font=_pil_font(20, True), fill=(140, 165, 210))
        y = 162
        shown = rows[:12]
        for i, r in enumerate(shown):
            fill = (26, 32, 56) if i % 2 == 0 else (19, 24, 44)
            draw.rounded_rectangle([16, y, 1084, y + 42], radius=10, fill=fill)
            in_jail = (r.get("jail_until") or 0) > now()
            draw.text((34, y + 9), str(i + 1), font=_pil_font(22, True), fill=(170, 185, 220))
            draw.text((84, y + 9), _pil_trunc(draw, r.get("name") or "—", _pil_font(22, True), 320),
                      font=_pil_font(22, True), fill=(255, 255, 255))
            _draw_stars(draw, 432 + 12, y + 21, r.get("stars") or 0, r=10, gap=27)
            draw.text((578, y + 10), _pil_trunc(draw, r.get("reason") or "—", _pil_font(21), 342),
                      font=_pil_font(21), fill=(215, 224, 248))
            st, col = ("В ТЮРЬМЕ", (245, 90, 90)) if in_jail else ("В РОЗЫСКЕ", (250, 185, 60))
            draw.text((936, y + 10), st, font=_pil_font(20, True), fill=col)
            y += 46
        if not shown:
            _center_text(draw, 550, 330, "Розыск пуст — преступников нет", 32, (170, 190, 225))
            y = 390
        draw.text((28, 672), f"Всего в розыске: {len(rows)}" + (f" · на планшете первые {len(shown)}" if len(rows) > len(shown) else ""),
                  font=_pil_font(21), fill=(150, 168, 205))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception as e:
        log.warning("планшет розыска: %s", e)
        return None


# ── тюрьма ──
async def faction_release(b, uid):
    """Срок вышел: снимаем тюрьму и розыск, сообщаем бывшему заключённому."""
    u = await b.db.q1("SELECT jail_until FROM users WHERE id=?", (uid,))
    if not u or not u.get("jail_until") or u["jail_until"] > now():
        return False
    await b.db.x("UPDATE users SET jail_until=0,jail_reason='' WHERE id=?", (uid,))
    await b.db.x("DELETE FROM pch_wanted WHERE user_id=?", (uid,))
    await b.send(uid, "🕊 Вы освободились из тюрьмы. Розыск снят, все команды снова доступны.")
    return True


async def faction_release_expired(b):
    for r in await b.db.q("SELECT id FROM users WHERE jail_until>0 AND jail_until<=?", (now(),)):
        await faction_release(b, r["id"])


# ── арест: сцена «коп ходит первым» ──
def arrest_kb(sess):
    aid = sess["id"]
    if sess["status"] == "cop_turn":
        return ikb([[("🏃 Погнаться (55%)", {"cmd": "arrest_act", "aid": aid, "act": "chase"}, "primary"),
                     ("🔫 По колёсам (40%)", {"cmd": "arrest_act", "aid": aid, "act": "shoot"}, "negative")]])
    if sess["status"] == "suspect_turn":
        return ikb([[("🏃 Бежать (60%)", {"cmd": "arrest_act", "aid": aid, "act": "run"}, "primary"),
                     ("🚗 Угнать (45%)", {"cmd": "arrest_act", "aid": aid, "act": "car"}, "secondary")],
                    [("🙌 Сдаться (−25% срока)", {"cmd": "arrest_act", "aid": aid, "act": "surrender"}, "positive")]])
    return None


def arrest_scene_text(sess, names):
    cop = names.get(sess["cop_id"], f"id{sess['cop_id']}")
    tgt = names.get(sess["target_id"], f"id{sess['target_id']}")
    if sess["status"] == "cop_turn":
        return (f"🚔 Сотрудник {cop} пытается задержать {tgt}.\n"
                f"⭐ Розыск нарушителя: {sess['stars']}/5 · срок при задержании — {sess['sentence_min']} мин.\n"
                f"⏳ Сейчас выбирает сотрудник: 🏃 Погнаться (55%) или 🔫 Стрелять по колёсам (40% — промах = побег гарантирован).")
    if sess["status"] == "suspect_turn":
        cop_act = "погнаться" if sess.get("cop_action") == "chase" else "стрелять по колёсам"
        return (f"🚔 Сотрудник {cop} выбрал: {cop_act} — поймать не удалось!\n"
                f"🏃 У нарушителя {tgt} есть 30 секунд:\n"
                f"• 🏃 Бежать — шанс побега 60%\n"
                f"• 🚗 Угнать машину — 45%, при провале +2 мин к сроку\n"
                f"• 🙌 Сдаться — 100% задержание, но срок −25% ({-(-sess['sentence_min'] * 3 // 4)} мин)")
    return sess.get("final_text") or "Сцена задержания завершена."


async def _arrest_edit_scene(b, sess, text, kb_str=None):
    if not sess or not sess.get("msg_id"):
        return
    p = dict(peer_id=sess["peer_id"], message_id=sess["msg_id"], message=text[:4000])
    if kb_str:
        p["keyboard"] = kb_str
    try:
        await b.vk("messages.edit", **p)
    except Exception:
        pass


async def _arrest_finish(b, sess, caught, sentence_min, cause):
    names, lns = await _fac_names(b, [sess["cop_id"], sess["target_id"]])
    cop, tgt = lns[sess["cop_id"]], lns[sess["target_id"]]
    if caught:
        jail_until = now() + int(sentence_min) * 60
        await b.db.x("UPDATE users SET jail_until=?,jail_reason=? WHERE id=?",
                     (jail_until, sess.get("reason") or "розыск", sess["target_id"]))
        final = (f"🚔 {cop} задержал {tgt}! {cause}\n"
                 f"🔒 Срок: {sentence_min} мин (до {dt(jail_until)[11:16]}). "
                 f"Розыск ({sess['stars']}★) снимется после освобождения.")
        await b.send(sess["target_id"],
                     f"🔒 Вас задержали! Срок в тюрьме: {sentence_min} мин. Причина: {sess.get('reason') or 'розыск'}. "
                     f"После освобождения розыск будет снят.")
    else:
        final = f"🏃 {tgt} ушёл от сотрудника {cop}! {cause}\n⭐ Розыск ({sess['stars']}★) остаётся — его можно задержать снова."
    await b.db.x("UPDATE pch_arrests SET status='done',sentence_min=?,final_text=? WHERE id=?",
                 (int(sentence_min), final, sess["id"]))
    sess = dict(sess, status="done", sentence_min=int(sentence_min), final_text=final)
    return None, final, None, sess


async def _arrest_timeout_locked(b, sess):
    names, _ = await _fac_names(b, [sess["cop_id"], sess["target_id"]])
    if sess["status"] == "cop_turn":
        caught = random.random() * 100 < 55
        if caught:
            return await _arrest_finish(b, sess, True, sess["sentence_min"],
                                        "Сотрудник замешкался, но всё же погнался и поймал нарушителя.")
        sess = dict(sess, status="suspect_turn", cop_action="chase", expires=now() + 30)
        await b.db.x("UPDATE pch_arrests SET status='suspect_turn',cop_action='chase',expires=? WHERE id=?",
                     (sess["expires"], sess["id"]))
        text = "⏳ Сотрудник не успел выбрать действие и автоматически погнался!\n" + arrest_scene_text(sess, names)
        await b.send(sess["target_id"], text, ikb=arrest_kb(sess))
        return None, text, arrest_kb(sess), sess
    if sess["status"] == "suspect_turn":
        mins = max(1, -(-sess["sentence_min"] * 3 // 4))
        sess = dict(sess, suspect_action="surrender")
        return await _arrest_finish(b, sess, True, mins,
                                    "Нарушитель не успел сбежать за 30 секунд и автоматически сдался.")
    return "❌ Сцена уже завершена.", None, None, sess


async def arrest_apply_action(b, aid, uid, action):
    """Ход сцены ареста. Возвращает (ошибка|тест, текст, клавиатура, сессия)."""
    lock = getattr(b, "faction_lock", None)
    if lock is None:
        lock = b.faction_lock = asyncio.Lock()
    async with lock:
        sess = await b.db.q1("SELECT * FROM pch_arrests WHERE id=?", (aid,))
        if not sess:
            return "❌ Сцена задержания не найдена.", None, None, None
        if sess["status"] not in ("cop_turn", "suspect_turn"):
            return "❌ Эта сцена уже завершена.", None, None, sess
        if sess["expires"] and sess["expires"] <= now():
            err, text, kb, sess2 = await _arrest_timeout_locked(b, sess)
            return "⏳ Время на действие вышло.", text, kb, sess2
        names, _ = await _fac_names(b, [sess["cop_id"], sess["target_id"]])
        if sess["status"] == "cop_turn":
            if uid != sess["cop_id"]:
                return "❌ Сейчас действие выбирает сотрудник.", None, None, sess
            if action not in ("chase", "shoot"):
                return "❌ Сотруднику доступно: погнаться или стрелять по колёсам.", None, None, sess
            roll = random.random() * 100
            sess = dict(sess, cop_action=action)
            if action == "shoot" and roll >= 40:
                return await _arrest_finish(b, sess, False, sess["sentence_min"],
                                            "Сотрудник выстрелил по колёсам и промахнулся — побег гарантирован.")
            if roll < (55 if action == "chase" else 40):
                act_txt = "погнался и поймал" if action == "chase" else "выстрелил по колёсам и попал"
                return await _arrest_finish(b, sess, True, sess["sentence_min"], f"Сотрудник {act_txt} нарушителя.")
            sess = dict(sess, status="suspect_turn", expires=now() + 30)
            await b.db.x("UPDATE pch_arrests SET status='suspect_turn',cop_action=?,expires=? WHERE id=?",
                         (action, sess["expires"], sess["id"]))
            text = arrest_scene_text(sess, names)
            await b.send(sess["target_id"], text, ikb=arrest_kb(sess))
            return None, text, arrest_kb(sess), sess
        # suspect_turn
        if uid != sess["target_id"]:
            return "❌ Сейчас действие выбирает нарушитель.", None, None, sess
        if action not in ("run", "car", "surrender"):
            return "❌ Нарушителю доступно: бежать, угнать машину или сдаться.", None, None, sess
        sess = dict(sess, suspect_action=action)
        roll = random.random() * 100
        if action == "surrender":
            mins = max(1, -(-sess["sentence_min"] * 3 // 4))
            return await _arrest_finish(b, sess, True, mins, "Нарушитель сдался.")
        if action == "run":
            if roll < 60:
                return await _arrest_finish(b, sess, False, sess["sentence_min"], "Нарушитель убежал.")
            return await _arrest_finish(b, sess, True, sess["sentence_min"], "Нарушитель споткнулся на бегу и был пойман.")
        # car
        if roll < 45:
            return await _arrest_finish(b, sess, False, sess["sentence_min"], "Нарушитель угнал машину и ушёл от погони.")
        return await _arrest_finish(b, sess, True, sess["sentence_min"] + 2,
                                    "Попытка угона провалилась, срок увеличен на 2 минуты.")


async def arrest_timeout(b, aid):
    lock = getattr(b, "faction_lock", None)
    if lock is None:
        lock = b.faction_lock = asyncio.Lock()
    async with lock:
        sess = await b.db.q1("SELECT * FROM pch_arrests WHERE id=?", (aid,))
        if not sess or sess["status"] not in ("cop_turn", "suspect_turn"):
            return None
        if not sess["expires"] or sess["expires"] > now():
            return None
        return await _arrest_timeout_locked(b, sess)


async def faction_tick(b):
    await faction_release_expired(b)
    for r in await b.db.q("SELECT id FROM pch_arrests WHERE status IN ('cop_turn','suspect_turn') AND expires>0 AND expires<=? ORDER BY expires LIMIT 20",
                          (now(),)):
        res = await arrest_timeout(b, r["id"])
        if res and res[1]:
            _, text, kb, sess = res
            if sess:
                await _arrest_edit_scene(b, sess, text, kb)


async def faction_loop(b):
    """Каждые 5 секунд: освобождение из тюрьмы и тайм-ауты сцен ареста (30 секунд)."""
    while True:
        await asyncio.sleep(5)
        try:
            await faction_tick(b)
        except Exception:
            log.exception("faction_loop")


async def arrest_start(b, c, tid):
    """Команда /arrest: проверка прав и старт сцены. Возвращает текст ошибки или None (сцена уже отправлена)."""
    fac, mem, ok = await faction_actor(b, c.uid, "arrest", direction="police")
    if not fac:
        return "❌ Вы не состоите во фракции."
    if fac["direction"] != "police":
        return "❌ Задерживать может только фракция «Правоохранительные органы»."
    if not ok:
        return "❌ Арест доступен полиции с ранга 5 (право arrest) и выше."
    if not tid or tid <= 0:
        return "❗ Укажите нарушителя: /arrest @user"
    if tid == c.uid:
        return "❌ Себя задерживать не нужно."
    if tid == OWNER:
        return "❌ Владельца бота задержать нельзя."
    await faction_release(b, tid)
    tu = await b.db.q1("SELECT jail_until FROM users WHERE id=?", (tid,))
    if tu and tu.get("jail_until") and tu["jail_until"] > now():
        return "❌ Этот игрок уже в тюрьме."
    w = await b.db.q1("SELECT * FROM pch_wanted WHERE user_id=? AND stars>0", (tid,))
    if not w:
        return "❌ У этого игрока нет розыска. Сначала выдайте звёзды: /su @user 1-5 «причина»."
    busy = await b.db.q1(
        "SELECT id FROM pch_arrests WHERE status IN ('cop_turn','suspect_turn') AND (cop_id=? OR target_id=?) LIMIT 1",
        (tid, tid))
    if busy:
        return "❌ Этот игрок уже участвует в сцене задержания."
    cop_busy = await b.db.q1(
        "SELECT id FROM pch_arrests WHERE status IN ('cop_turn','suspect_turn') AND cop_id=? LIMIT 1", (c.uid,))
    if cop_busy:
        return "❌ У вас уже идёт сцена задержания."
    stars = int(w["stars"] or 0)
    sentence = stars * 5
    cur = await b.db.x(
        "INSERT INTO pch_arrests(cop_id,target_id,faction_id,peer_id,status,stars,sentence_min,reason,created,expires) "
        "VALUES(?,?,?,?, 'cop_turn',?,?,?, ?,?)",
        (c.uid, tid, fac["id"], c.peer, stars, sentence, w["reason"] or "", now(), now() + 30))
    aid = cur if isinstance(cur, int) and cur > 0 else None
    if not aid:
        row = await b.db.q1("SELECT id FROM pch_arrests WHERE cop_id=? AND status='cop_turn' ORDER BY id DESC LIMIT 1", (c.uid,))
        aid = row["id"] if row else 0
    sess = await b.db.q1("SELECT * FROM pch_arrests WHERE id=?", (aid,))
    names, lns = await _fac_names(b, [c.uid, tid])
    text = arrest_scene_text(sess, names)
    mid = await b.send(c.peer, text, ikb=arrest_kb(sess))
    if isinstance(mid, int) and mid > 0:
        await b.db.x("UPDATE pch_arrests SET msg_id=? WHERE id=?", (mid, aid))
    await b.send(tid, f"🚔 Сотрудник {lns.get(c.uid, '')} пытается вас задержать! "
                     f"Розыск: {stars}/5 · срок при задержании {sentence} мин. "
                     f"Сначала выберет сотрудник, затем у вас будет 30 секунд на побег.")
    return None


async def arrest_command_choice(b, c, action):
    sess = await b.db.q1(
        "SELECT * FROM pch_arrests WHERE status IN ('cop_turn','suspect_turn') AND (cop_id=? OR target_id=?) ORDER BY id DESC LIMIT 1",
        (c.uid, c.uid))
    if not sess:
        return await c.reply("❌ У вас нет активной сцены задержания.")
    err, text, kb, sess2 = await arrest_apply_action(b, sess["id"], c.uid, action)
    if err:
        return await c.reply(err)
    await _arrest_edit_scene(b, sess2 or sess, text, kb)
    return await c.reply(text)


# ── команды фракций ──
@command("invite")
async def h_faction_invite(b, c):
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите игрока: /invite @user")
    query = _clean_phrase(rest) if c.uid == OWNER else ""
    fac, mem, ok = await faction_actor(b, c.uid, "invite", query=query)
    if not fac:
        if c.uid == OWNER and query:
            return await c.reply("❌ Фракция не найдена. Укажите название или id после игрока: /invite @user <фракция|id>")
        return await c.reply("❌ Вы не состоите во фракции.")
    if not ok:
        return await c.reply("❌ Приглашать могут лидер фракции (ранг 10) и владелец.")
    if tid == c.uid:
        return await c.reply("❌ Себя приглашать не нужно.")
    if await faction_of(b, tid):
        return await c.reply("❌ Этот игрок уже состоит во фракции. Сначала он должен выйти/быть исключённым.")
    old = await b.db.q1("SELECT id FROM pch_faction_invites WHERE faction_id=? AND user_id=? AND status='pending'",
                        (fac["id"], tid))
    if old:
        return await c.reply("❌ Приглашение этому игроку уже отправлено.")
    cur = await b.db.x("INSERT INTO pch_faction_invites(faction_id,user_id,inviter,status,ts) VALUES(?,?,?,'pending',?)",
                       (fac["id"], tid, c.uid, now()))
    iid = cur if isinstance(cur, int) and cur > 0 else None
    if not iid:
        row = await b.db.q1("SELECT id FROM pch_faction_invites WHERE faction_id=? AND user_id=? AND status='pending' ORDER BY id DESC LIMIT 1",
                            (fac["id"], tid))
        iid = row["id"] if row else 0
    names, lns = await _fac_names(b, [c.uid])
    kb = ikb([[("✅ Вступить", {"cmd": "faction_inv", "iid": iid, "act": "accept"}, "positive"),
               ("❌ Отклонить", {"cmd": "faction_inv", "iid": iid, "act": "decline"}, "negative")]])
    await b.send(tid, f"🛡 {lns.get(c.uid, '')} приглашает вас во фракцию «{fac['name']}» "
                     f"({FACTION_DIRS.get(fac['direction'], '')}).\n"
                     f"Нажмите «Вступить» или отклоните приглашение. Также можно: /фракция принять",
                 ikb=kb)
    return await c.reply(f"✅ Приглашение во фракцию «{fac['name']}» отправлено игроку в личку.")


@command("uninvite")
async def h_faction_uninvite(b, c):
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите игрока: /uninvite @user «причина»")
    fac, mem, ok = await faction_actor(b, c.uid, "uninvite")
    if c.uid == OWNER:
        tfac = await faction_of(b, tid)
        if tfac:
            fac, mem, ok = tfac, {"user_id": c.uid, "faction_id": tfac["id"], "rank": 10}, True
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if not ok:
        return await c.reply("❌ Исключать могут лидер фракции (ранг 10) и владелец.")
    tm = await faction_member(b, fac["id"], tid)
    if not tm:
        return await c.reply("❌ Этот игрок не состоит в вашей фракции.")
    if tid == OWNER and c.uid != OWNER:
        return await c.reply("❌ Владельца бота исключить нельзя.")
    if int(tm["rank"] or 0) >= 10 and c.uid != OWNER:
        return await c.reply("❌ Лидера может исключить только владелец.")
    if tid == c.uid and c.uid != OWNER:
        return await c.reply("❌ Себя так не выгнать — понизьте ранг или попросите владельца.")
    reason = _clean_phrase(rest) or "без причины"
    await b.db.x("DELETE FROM pch_faction_members WHERE user_id=?", (tid,))
    await b.db.x("DELETE FROM pch_faction_invites WHERE faction_id=? AND user_id=? AND status='pending'", (fac["id"], tid))
    await b.db.x("UPDATE pch_arrests SET status='cancelled' WHERE cop_id=? AND status IN ('cop_turn','suspect_turn')", (tid,))
    names, lns = await _fac_names(b, [c.uid])
    await b.send(tid, f"🛡 Вы исключены из фракции «{fac['name']}». Причина: {reason}")
    await b.log_a(c.uid, "faction_uninvite", tid, f"{fac['name']}: {reason}")
    return await c.reply(f"✅ {lns.get(tid, 'Игрок')} исключён из фракции «{fac['name']}». Причина: {reason}")


@command("rank")
async def h_faction_rank(b, c):
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите игрока и ранг 0-9: /rank @user 5")
    num = None
    for tok in rest.split():
        if re.fullmatch(r"\d{1,2}", tok):
            num = int(tok)
            break
    if num is None:
        return await c.reply("❗ Укажите ранг 0-9: /rank @user 5")
    if num < 0 or num > 10:
        return await c.reply("❗ Ранг должен быть от 0 до 10.")
    fac, mem, ok = await faction_actor(b, c.uid, "rank")
    if c.uid == OWNER:
        tfac = await faction_of(b, tid)
        if tfac:
            fac, mem, ok = tfac, {"user_id": c.uid, "faction_id": tfac["id"], "rank": 10}, True
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if not ok:
        return await c.reply("❌ Ранги могут менять лидер фракции (ранг 10) и владелец.")
    if num >= 10 and c.uid != OWNER:
        return await c.reply("❌ Лидером (ранг 10) может назначить только владелец: /админ фракция лидер @user <фракция>")
    tm = await faction_member(b, fac["id"], tid)
    if not tm:
        return await c.reply("❌ Этот игрок не состоит в вашей фракции.")
    if tid == c.uid and c.uid != OWNER:
        return await c.reply("❌ Свой ранг менять нельзя.")
    names, lns = await _fac_names(b, [tid])
    if num >= 10:
        await faction_appoint_leader(b, fac, tid)
    else:
        await b.db.x("UPDATE pch_faction_members SET rank=? WHERE user_id=?", (num, tid))
        if int(tm["rank"] or 0) >= 10:
            await b.db.x("UPDATE pch_factions SET leader_id=0,updated=? WHERE id=?", (now(), fac["id"]))
    await b.send(tid, f"🛡 Ваш ранг во фракции «{fac['name']}» изменён на {num} · {faction_rank_title(fac['direction'], num)}.")
    await b.log_a(c.uid, "faction_rank", tid, f"{fac['name']}: ранг {num}")
    return await c.reply(f"✅ {lns.get(tid, 'Игроку')} выдан ранг {num} · {faction_rank_title(fac['direction'], num)} "
                         f"во фракции «{fac['name']}».")


@command("gov", "гос")
async def h_gov(b, c):
    query = ""
    parts = c.raw.strip().split(None, 1)
    if parts and parts[0].lower().startswith("faction:"):
        query = parts[0].split(":", 1)[1]
        c.raw = parts[1] if len(parts) > 1 else ""
    fac, mem, ok = await faction_actor(b, c.uid, "gov", query=query)
    if not fac:
        if c.uid == OWNER and query:
            return await c.reply("❌ Фракция не найдена. Использование: /gov faction:<id> «текст»")
        return await c.reply("❌ Вы не состоите во фракции.")
    if not ok:
        return await c.reply("❌ Государственные новости может отправлять лидер фракции (ранг 10) и владелец.")
    text = _clean_phrase(c.raw)
    if not text:
        return await c.reply("❗ Укажите текст: /gov «текст новости»")
    sender = (c.u or {}).get("name") or (await b.user(c.uid))["name"]
    msg = f"📣 [ГОС] [{fac['name']}] [{sender}] {text}"
    b.spawn(gov_broadcast(b, msg))
    return await c.reply("✅ Сообщение ушло во все чаты и лички.")


@command("su")
async def h_su(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "su", direction="police")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "police":
        return await c.reply("❌ Розыск может выдавать только фракция «Правоохранительные органы».")
    if not ok:
        return await c.reply("❌ /su доступно полиции с ранга 5 (право su) и выше.")
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите нарушителя: /su @user 1-5 «причина»")
    toks = rest.split()
    stars = None
    for i, tok in enumerate(toks):
        if re.fullmatch(r"[1-5]", tok):
            stars = int(tok)
            reason = _clean_phrase(" ".join(toks[i + 1:]))
            break
    if stars is None:
        return await c.reply("❗ Укажите звёзды розыска от 1 до 5: /su @user 3 «причина»")
    if tid == c.uid:
        return await c.reply("❌ Себе розыск не выдаётся.")
    if tid == OWNER:
        return await c.reply("❌ Владельцу бота розыск не выдаётся.")
    await faction_release(b, tid)
    tu = await b.db.q1("SELECT jail_until FROM users WHERE id=?", (tid,))
    if tu and tu.get("jail_until") and tu["jail_until"] > now():
        return await c.reply("❌ Этот игрок уже в тюрьме — розыск после освобождения у него снимется сам.")
    busy = await b.db.q1(
        "SELECT id FROM pch_arrests WHERE status IN ('cop_turn','suspect_turn') AND (cop_id=? OR target_id=?) LIMIT 1",
        (tid, tid))
    if busy:
        return await c.reply("❌ Сейчас идёт сцена задержания этого игрока.")
    reason = reason or "без причины"
    await b.db.x(
        "INSERT OR REPLACE INTO pch_wanted(user_id,stars,reason,issuer,faction_id,ts) VALUES(?,?,?,?,?,?)",
        (tid, stars, reason, c.uid, fac["id"], now()))
    names, lns = await _fac_names(b, [c.uid, tid])
    card = wanted_card_image(names.get(tid, f"id{tid}"), stars, reason, names.get(c.uid, ""), fac["name"])
    text = (f"🚔 Сотрудник {lns.get(c.uid, '')} выдал розыск {lns.get(tid, '')}: {'★' * stars}"
            f"{'☆' * (5 - stars)} ({stars}/5)\nПричина: {reason}")
    await c.reply(text, img_data=card)
    await b.send(tid, f"🚨 Вам выдан розыск: {stars}/5 ★\nПричина: {reason}\n"
                     f"Выдал: {names.get(c.uid, '')} · фракция «{fac['name']}». "
                     f"При задержании срок составит {stars * 5} мин.",
                 img_data=card)
    await b.log_a(c.uid, "su", tid, f"{stars}★ {reason}")
    return None


@command("arrest")
async def h_arrest(b, c):
    tid, _ = await b.target(c)
    if not tid and c.args:
        return await c.reply("❗ Укажите нарушителя: /arrest @user")
    err = await arrest_start(b, c, tid)
    if err:
        return await c.reply(err)
    return None


@command("wanted")
async def h_wanted(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "wanted", direction="police")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "police":
        return await c.reply("❌ Планшет розыска доступен только фракции «Правоохранительные органы».")
    if not ok:
        return await c.reply("❌ /wanted доступно полиции с ранга 5 (право wanted) и выше.")
    rows = await b.db.q(
        "SELECT w.user_id,w.stars,w.reason,w.issuer,w.ts,u.name,u.jail_until FROM pch_wanted w "
        "JOIN users u ON u.id=w.user_id WHERE w.stars>0 ORDER BY w.stars DESC,w.ts ASC")
    img = wanted_tablet_image(rows, fac["name"])
    if not rows:
        return await c.reply("🟥 ПЛАНШЕТ РОЗЫСКА\nЧисто: преступников в розыске нет.", img_data=img)
    lines = [f"🟥 ПЛАНШЕТ РОЗЫСКА · «{fac['name']}»", "━━━━━━━━━━━━━━"]
    for i, r in enumerate(rows[:20], 1):
        jail = f" · 🔒 в тюрьме до {dt(r['jail_until'])[11:16]}" if (r.get("jail_until") or 0) > now() else ""
        lines.append(f"{i}. {ln({'id': r['user_id'], 'name': r['name'] or ''})} — {'★' * r['stars']}"
                     f"{'☆' * (5 - r['stars'])} ({r['reason'] or '—'}){jail}")
    if len(rows) > 20:
        lines.append(f"… и ещё {len(rows) - 20} (полный список — на планшете ниже)")
    return await c.reply("\n".join(lines), img_data=img)


@command("погнаться")
async def h_arrest_chase(b, c):
    return await arrest_command_choice(b, c, "chase")


@command("стрелять")
async def h_arrest_shoot(b, c):
    return await arrest_command_choice(b, c, "shoot")


@command("бежать")
async def h_arrest_run(b, c):
    return await arrest_command_choice(b, c, "run")


@command("угнать")
async def h_arrest_car(b, c):
    return await arrest_command_choice(b, c, "car")


@command("сдаться")
async def h_arrest_surrender(b, c):
    return await arrest_command_choice(b, c, "surrender")


@command("фракция", "faction")
async def h_faction(b, c):
    sub = c.args[0].lower() if c.args else ""
    if sub == "список":
        facs = await b.db.q("SELECT * FROM pch_factions ORDER BY id")
        if not facs:
            return await c.reply("🛡 Фракций пока нет. Создаёт владелец: /админ фракция создать «название» «направление»")
        lines = ["🛡 ФРАКЦИИ", "━━━━━━━━━━━━━━"]
        for f in facs:
            cnt = (await b.db.q1("SELECT COUNT(*) n FROM pch_faction_members WHERE faction_id=?", (f["id"],)))["n"]
            lines.append(f"#{f['id']} «{f['name']}» — {FACTION_DIRS.get(f['direction'], f['direction'])} · участников: {cnt}")
        return await c.reply("\n".join(lines))
    if sub == "права":
        fac, mem, _ = await faction_actor(b, c.uid)
        if not fac:
            return await c.reply("❌ Вы не состоите во фракции. Владельцу для чужой фракции: /админ фракция права <id> <ранг> <право> <вкл|выкл>")
        if len(c.args) >= 4:
            try:
                rank = int(c.args[1])
            except Exception:
                return await c.reply("❗ Формат: /фракция права <ранг 0-10> <право> <вкл|выкл|сброс>")
            perm = FACTION_PERM_ALIASES.get(c.args[2].lower())
            if perm is None:
                return await c.reply("❗ Право: invite, uninvite, rank, gov, su, arrest, wanted")
            val = c.args[3].lower()
            if val in ("сброс", "default", "auto"):
                allowed = None
            elif val in ("вкл", "on", "1", "да", "true"):
                allowed = True
            elif val in ("выкл", "off", "0", "нет", "false"):
                allowed = False
            else:
                return await c.reply("❗ Третий аргумент: вкл, выкл или сброс")
            if c.uid != OWNER:
                _, _, ok_rank = await faction_actor(b, c.uid, "rank")
                if not ok_rank:
                    return await c.reply("❌ Права рангов может менять только лидер фракции и владелец.")
                if rank >= 10:
                    return await c.reply("❌ Права лидерского ранга (10) меняет только владелец.")
            await faction_set_perm(b, fac["id"], rank, perm, allowed)
            st = "сброшено к умолчанию" if allowed is None else ("включено" if allowed else "выключено")
            return await c.reply(f"✅ Фракция «{fac['name']}»: рангу {rank} право {perm} — {st}.")
        lines = [f"🛡 ПРАВА РАНГОВ · «{fac['name']}»", "━━━━━━━━━━━━━━",
                 "Права: invite, uninvite, rank, gov, su, arrest, wanted"]
        for rank in (0, 1, 5, 9, 10):
            mem_r = {"rank": rank}
            marks = []
            for p in FACTION_PERMS:
                marks.append(f"{p}:{'✅' if await faction_has_perm(b, fac, mem_r, p) else '—'}")
            lines.append(f"{rank} · {faction_rank_title(fac['direction'], rank)}: " + " ".join(marks))
        lines.append("\nМенять права: /фракция права <ранг> <право> <вкл|выкл|сброс> (лидер — ранги 0-9, владелец — любые)")
        return await c.reply("\n".join(lines))
    if sub in ("принять", "войти"):
        inv = await b.db.q1("SELECT id FROM pch_faction_invites WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 1",
                            (c.uid,))
        if not inv:
            return await c.reply("❌ У вас нет подтверждённых приглашений во фракцию.")
        return await c.reply(await faction_invite_respond(b, inv["id"], c.uid, True))
    if sub in ("отклонить", "отказаться", "выйти"):
        if sub == "выйти":
            fac, mem, _ = await faction_actor(b, c.uid)
            if not fac:
                return await c.reply("❌ Вы не состоите во фракции.")
            if int(mem["rank"] or 0) >= 10:
                return await c.reply("❌ Лидер не может просто выйти — назначьте преемника через владельца.")
            await b.db.x("DELETE FROM pch_faction_members WHERE user_id=?", (c.uid,))
            return await c.reply(f"✅ Вы вышли из фракции «{fac['name']}».")
        inv = await b.db.q1("SELECT id FROM pch_faction_invites WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 1",
                            (c.uid,))
        if not inv:
            return await c.reply("❌ У вас нет pending приглашений во фракцию.")
        return await c.reply(await faction_invite_respond(b, inv["id"], c.uid, False))
    if sub in ("", "инфо", "info"):
        fac, mem, _ = await faction_actor(b, c.uid)
        if not fac:
            return await c.reply("❌ Вы не состоите во фракции. Посмотреть все фракции: /фракция список")
        return await c.reply(await faction_info_text(b, fac))
    return await c.reply("Использование: /фракция · /фракция инфо · /фракция список · /фракция права · /фракция принять")


@command("админ", "admin")
async def h_admin_faction(b, c):
    """Команды владельца для фракций: /админ фракция создать|удалить|список|лидер|права|инфо"""
    if not await b.owner_only(c):
        return
    args = c.args
    if len(args) < 2 or args[0].lower() not in ("фракция", "faction"):
        return await c.reply("👑 ВЛАДЕЛЕЦ · ФРАКЦИИ\n"
                             "/админ фракция создать <название> <направление>\n"
                             "Направления: Правоохранительные органы · Правительство · Здравоохранение · Новостная программа\n"
                             "/админ фракция список\n"
                             "/админ фракция лидер @user <название|id>\n"
                             "/админ фракция права <id> <ранг> <право> <вкл|выкл|сброс>\n"
                             "/админ фракция инфо <название|id>\n"
                             "/админ фракция удалить <название|id>")
    sub = args[1].lower()
    if sub in ("создать", "create", "new"):
        rest = " ".join(args[2:])
        key, alias, pos = faction_dir_from_text(rest)
        if not key:
            return await c.reply("❗ Укажите направление: Правоохранительные органы · Правительство · "
                                 "Здравоохранение · Новостная программа\nПример: /админ фракция создать Полиция Правоохранительные органы")
        name = _clean_phrase(rest[:pos] + " " + rest[pos + len(alias):])
        if len(name) < 2:
            return await c.reply("❗ Укажите название фракции: /админ фракция создать <название> <направление>")
        rows = await b.db.q("SELECT name FROM pch_factions")
        if any((r["name"] or "").lower() == name.lower() for r in rows):
            return await c.reply("❌ Фракция с таким названием уже существует.")
        cur = await b.db.x("INSERT INTO pch_factions(name,direction,leader_id,created,updated) VALUES(?,?,?,?,?)",
                           (name, key, OWNER, now(), now()))
        fid = cur if isinstance(cur, int) and cur > 0 else None
        if not fid:
            row = await b.db.q1("SELECT id FROM pch_factions WHERE lower(name)=lower(?)", (name,))
            fid = row["id"] if row else 0
        owner_note = ""
        if not await faction_of(b, OWNER):
            await b.db.x("INSERT INTO pch_faction_members(user_id,faction_id,rank,joined) VALUES(?,?,10,?)",
                         (OWNER, fid, now()))
            owner_note = " Вы — лидер (ранг 10)."
        else:
            owner_note = " Вы уже состоите в другой фракции, поэтому лидером назначьте человека: /админ фракция лидер @user " + str(fid)
        await b.log_a(OWNER, "faction_create", fid, f"{name} ({FACTION_DIRS[key]})")
        return await c.reply(f"✅ Фракция «{name}» создана (id {fid}). Направление: {FACTION_DIRS[key]}.{owner_note}")
    if sub in ("список", "list"):
        return await _faction_list_text(b, c)
    if sub in ("удалить", "delete", "del"):
        fac = await faction_by_query(b, " ".join(args[2:]))
        if not fac:
            return await c.reply("❌ Фракция не найдена. Укажите название или id: /админ фракция удалить <название|id>")
        cnt = (await b.db.q1("SELECT COUNT(*) n FROM pch_faction_members WHERE faction_id=?", (fac["id"],)))["n"]
        await b.db.x("DELETE FROM pch_faction_members WHERE faction_id=?", (fac["id"],))
        await b.db.x("DELETE FROM pch_faction_invites WHERE faction_id=?", (fac["id"],))
        await b.db.x("DELETE FROM pch_faction_rank_perms WHERE faction_id=?", (fac["id"],))
        await b.db.x("DELETE FROM pch_wanted WHERE faction_id=?", (fac["id"],))
        await b.db.x("DELETE FROM pch_arrests WHERE faction_id=?", (fac["id"],))
        await b.db.x("DELETE FROM pch_factions WHERE id=?", (fac["id"],))
        await b.log_a(OWNER, "faction_delete", fac["id"], fac["name"])
        return await c.reply(f"✅ Фракция «{fac['name']}» удалена. Участников выведено: {cnt}.")
    if sub in ("лидер", "назначить", "главой", "leader"):
        rest = " ".join(args[2:])
        tid, left = await b.target(c, rest)
        fac = await faction_by_query(b, left)
        if not tid or not fac:
            return await c.reply("❗ Формат: /админ фракция лидер @user <название|id фракции>")
        curfac = await faction_of(b, tid)
        if curfac and curfac["id"] != fac["id"]:
            return await c.reply(f"❌ Этот игрок уже во фракции «{curfac['name']}». Игрок может быть только в одной фракции.")
        await faction_appoint_leader(b, fac, tid)
        names, lns = await _fac_names(b, [tid])
        await b.send(tid, f"👑 Владелец назначил вас лидером фракции «{fac['name']}» (ранг 10).")
        await b.log_a(OWNER, "faction_leader", tid, fac["name"])
        return await c.reply(f"✅ {lns.get(tid, 'Игрок')} — лидер фракции «{fac['name']}» (ранг 10). Прошлый лидер понижен до 9.")
    if sub == "права":
        if len(args) < 6:
            return await c.reply("❗ Формат: /админ фракция права <id> <ранг> <право> <вкл|выкл|сброс>")
        try:
            fid, rank = int(args[2]), int(args[3])
        except Exception:
            return await c.reply("❗ Формат: /админ фракция права <id> <ранг> <право> <вкл|выкл|сброс>")
        fac = await b.db.q1("SELECT * FROM pch_factions WHERE id=?", (fid,))
        perm = FACTION_PERM_ALIASES.get(args[4].lower())
        if not fac or perm is None or not (0 <= rank <= 10):
            return await c.reply("❗ Проверьте id фракции, ранг 0-10 и право: invite, uninvite, rank, gov, su, arrest, wanted")
        val = args[5].lower()
        allowed = None if val in ("сброс", "default", "auto") else True if val in ("вкл", "on", "1", "да", "true") else False if val in ("выкл", "off", "0", "нет", "false") else "bad"
        if allowed == "bad":
            return await c.reply("❗ Последнее значение: вкл, выкл или сброс")
        await faction_set_perm(b, fid, rank, perm, allowed)
        st = "сброшено к умолчанию" if allowed is None else ("включено" if allowed else "выключено")
        return await c.reply(f"✅ Фракция «{fac['name']}»: рангу {rank} право {perm} — {st}.")
    if sub in ("инфо", "info"):
        fac = await faction_by_query(b, " ".join(args[2:]))
        if not fac:
            return await c.reply("❌ Фракция не найдена. Укажите название или id.")
        return await c.reply(await faction_info_text(b, fac))
    return await c.reply("Использование: /админ фракция создать|удалить|список|лидер|права|инфо")


async def _faction_list_text(b, c):
    facs = await b.db.q("SELECT * FROM pch_factions ORDER BY id")
    if not facs:
        return await c.reply("🛡 Фракций пока нет. Создаёт владелец: /админ фракция создать «название» «направление»")
    lines = ["🛡 ФРАКЦИИ", "━━━━━━━━━━━━━━"]
    for f in facs:
        cnt = (await b.db.q1("SELECT COUNT(*) n FROM pch_faction_members WHERE faction_id=?", (f["id"],)))["n"]
        lines.append(f"#{f['id']} «{f['name']}» — {FACTION_DIRS.get(f['direction'], f['direction'])} · участников: {cnt}")
    return await c.reply("\n".join(lines))



# ── РП-спецкоманды направлений: правительство / полиция / новости ──
def decree_image(text, faction_name, sender, number, ts=None, repealed=False):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1100, 720), (238, 230, 205))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([18, 18, 1082, 702], radius=14, outline=(120, 95, 45), width=5)
        draw.rounded_rectangle([34, 34, 1066, 686], radius=10, outline=(160, 130, 70), width=2)
        title = f"УКАЗ №{number}"
        bb = draw.textbbox((0, 0), title, font=_pil_font(56, True))
        draw.text(((1100 - (bb[2] - bb[0])) // 2, 62), title, font=_pil_font(56, True), fill=(90, 65, 25))
        bb = draw.textbbox((0, 0), faction_name or "", font=_pil_font(26, True))
        draw.text(((1100 - (bb[2] - bb[0])) // 2, 138), _pil_trunc(draw, faction_name or "", _pil_font(26, True), 900),
                  font=_pil_font(26, True), fill=(120, 95, 45))
        draw.line([180, 190, 920, 190], fill=(150, 120, 65), width=3)
        # Текст обязан помещаться в рамку целиком: шрифт уменьшается, пока все строки не влезут
        body = text or ""
        size = 28
        lines = _pil_wrap(draw, body, _pil_font(size), 940)
        while size > 16 and len(lines) > int((640 - 225) / (size + 12)):
            size -= 2
            lines = _pil_wrap(draw, body, _pil_font(size), 940)
        max_lines = int((640 - 225) / (size + 12))
        if len(lines) > max_lines:  # даже на минимальном шрифте не влезло — крайняя мера
            lines = lines[:max_lines]
            if lines:
                lines[-1] = _pil_trunc(draw, lines[-1] + " …", _pil_font(size), 940)
        yy = 225
        for line in lines:
            draw.text((80, yy), line, font=_pil_font(size), fill=(45, 38, 28))
            yy += size + 12
        draw.text((80, 642), dt(now())[:16] if ts is None else (dt(ts)[:16] if ts else "дата не сохранилась"),
                  font=_pil_font(22), fill=(105, 90, 60))
        sig = f"— {_pil_trunc(draw, sender or '', _pil_font(25, True), 420)}"
        bb = draw.textbbox((0, 0), sig, font=_pil_font(25, True))
        draw.text((1066 - (bb[2] - bb[0]) - 46, 638), sig, font=_pil_font(25, True), fill=(45, 38, 28))
        draw.ellipse([86, 540, 190, 644], fill=(168, 32, 42), outline=(120, 20, 30), width=3)
        _draw_star(draw, 138, 592, 30, True)
        if repealed:
            try:
                stamp = Image.new("RGBA", (560, 140), (0, 0, 0, 0))
                sd = ImageDraw.Draw(stamp)
                sd.rounded_rectangle([6, 6, 554, 134], radius=18, outline=(178, 38, 48), width=8)
                stxt = "ОТМЕНЁН"
                bb = sd.textbbox((0, 0), stxt, font=_pil_font(84, True))
                sd.text(((560 - (bb[2] - bb[0])) // 2, 24), stxt, font=_pil_font(84, True), fill=(178, 38, 48))
                _bic = getattr(getattr(Image, "Resampling", Image), "BICUBIC", 3)
                stamp = stamp.rotate(12, expand=True, resample=_bic)
                img.paste(stamp, ((1100 - stamp.width) // 2, 300), stamp.split()[3])
            except Exception:
                pass
        buf = BytesIO()
        img.save(buf, "JPEG", quality=86)
        return buf.getvalue()
    except Exception as e:
        log.warning("картинка указа: %s", e)
        return None


def fine_image(name, amount, reason, officer, faction_name):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (900, 500), (18, 22, 38))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 900, 84], fill=(150, 60, 20))
        draw.text((26, 18), "ШТРАФ", font=_pil_font(48, True), fill=(255, 255, 255))
        draw.text((560, 28), f"{int(amount):,}".replace(",", " "), font=_pil_font(42, True), fill=(255, 220, 140))
        draw.text((26, 108), "Нарушитель:", font=_pil_font(22, True), fill=(140, 160, 200))
        draw.text((26, 138), _pil_trunc(draw, name or "—", _pil_font(34, True), 840),
                  font=_pil_font(34, True), fill=(255, 255, 255))
        draw.text((26, 205), "Причина:", font=_pil_font(22, True), fill=(140, 160, 200))
        yy = 238
        for line in _pil_wrap(draw, reason or "без причины", _pil_font(25), 840)[:4]:
            draw.text((26, yy), line, font=_pil_font(25), fill=(230, 236, 255))
            yy += 33
        draw.text((26, 448), f"Выписал: {_pil_trunc(draw, officer or '—', _pil_font(20), 380)} · "
                             f"{_pil_trunc(draw, faction_name or '', _pil_font(20), 380)} · {dt(now())[:16]}",
                  font=_pil_font(20), fill=(150, 165, 200))
        draw.rounded_rectangle([8, 8, 892, 492], radius=16, outline=(150, 60, 20), width=4)
        buf = BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception as e:
        log.warning("квитанция штрафа: %s", e)
        return None


def news_image(text, faction_name, sender, urgent=False):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1100, 620), (13, 20, 38))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 1100, 104], fill=(170, 30, 35) if urgent else (25, 60, 130))
        draw.text((30, 22), "СРОЧНО" if urgent else "НОВОСТИ", font=_pil_font(54, True), fill=(255, 255, 255))
        bb = draw.textbbox((0, 0), faction_name or "", font=_pil_font(26, True))
        draw.text((1070 - (bb[2] - bb[0]), 48), _pil_trunc(draw, faction_name or "", _pil_font(26, True), 430),
                  font=_pil_font(26, True), fill=(255, 220, 150))
        yy = 150
        for line in _pil_wrap(draw, text or "", _pil_font(36, True), 1000)[:7]:
            draw.text((40, yy), line, font=_pil_font(36, True), fill=(240, 244, 255))
            yy += 50
        draw.line([40, 560, 1060, 560], fill=(70, 90, 140), width=2)
        draw.text((40, 572), f"{sender or ''} · {dt(now())[:16]}", font=_pil_font(22), fill=(150, 170, 210))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=86)
        return buf.getvalue()
    except Exception as e:
        log.warning("картинка новости: %s", e)
        return None


DECREE_PLACEHOLDER = ("Текст этого указа не сохранился: он был издан до архива указов. "
                      "Сохранились номер и сам факт издания.")


async def decree_faction(b, uid):
    """Правительство для архива указов: своя фракция, если она правительственная; владельцу —
    любая правительственная; остальным — первая созданная. Архив доступен всем игрокам."""
    mem = await b.db.q1("SELECT faction_id FROM pch_faction_members WHERE user_id=?", (uid,))
    if mem:
        fac = await b.db.q1("SELECT * FROM pch_factions WHERE id=?", (mem["faction_id"],))
        if fac and fac["direction"] == "gov":
            return fac
    if uid == OWNER:
        fac = await faction_resolve_for_owner(b, direction="gov")
        if fac:
            return fac
    return await b.db.q1("SELECT * FROM pch_factions WHERE direction='gov' ORDER BY id LIMIT 1")


def decree_list_image(faction_name, rows, total):
    """Фото-список указов для /указы в стиле decree_image. rows — записи из pch_decrees
    по возрастанию номера; на фото попадают последние 25."""
    if Image is None or not rows:
        return None
    try:
        from io import BytesIO
        shown = rows[-25:]
        height = 286 + len(shown) * 40 + (30 if total > len(shown) else 0)
        img = Image.new("RGB", (1100, height), (238, 230, 205))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([18, 18, 1082, height - 18], radius=14, outline=(120, 95, 45), width=5)
        draw.rounded_rectangle([34, 34, 1066, height - 34], radius=10, outline=(160, 130, 70), width=2)
        title = "УКАЗЫ"
        bb = draw.textbbox((0, 0), title, font=_pil_font(54, True))
        draw.text(((1100 - (bb[2] - bb[0])) // 2, 56), title, font=_pil_font(54, True), fill=(90, 65, 25))
        sub = f"{faction_name or ''} · всего: {total}"
        bb = draw.textbbox((0, 0), sub, font=_pil_font(26, True))
        draw.text(((1100 - (bb[2] - bb[0])) // 2, 130), _pil_trunc(draw, sub, _pil_font(26, True), 900),
                  font=_pil_font(26, True), fill=(120, 95, 45))
        draw.line([180, 182, 920, 182], fill=(150, 120, 65), width=3)
        yy = 212
        for r in shown:
            snippet = " ".join((r.get("text") or DECREE_PLACEHOLDER).split())
            if r.get("repealed"):
                snippet = "[отменён] " + snippet
            if len(snippet) > 54:
                snippet = snippet[:54].rstrip() + "…"
            when = dt(r["ts"])[:10] if r.get("ts") else "без даты"
            num_part = f"№{r['num']}  "
            date_part = f"   ·   {when}"
            avail = 950 - draw.textlength(num_part, font=_pil_font(26)) - draw.textlength(date_part, font=_pil_font(26))
            snippet = _pil_trunc(draw, snippet, _pil_font(26), max(int(avail), 120))
            draw.text((80, yy), num_part + snippet + date_part, font=_pil_font(26), fill=(45, 38, 28))
            yy += 40
        if total > len(shown):
            note = f"…и ещё {total - len(shown)} раньше. Любой указ открывается по номеру: /указ <номер>"
        else:
            note = "Полный текст указа: /указ <номер>"
        draw.text((80, yy + 2), _pil_trunc(draw, note, _pil_font(22), 950), font=_pil_font(22), fill=(105, 90, 60))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=86)
        return buf.getvalue()
    except Exception as e:
        log.warning("список указов: картинка: %s", e)
        return None


@command("указ", "ukaz")
async def h_decree(b, c):
    raw = (c.raw or "").strip()
    # /указ отменить <номер> — отменить указ (лидер правительства/владелец);
    # текст остаётся в архиве с пометкой «отменён», из выдачи не исчезает бесследно
    cparts = raw.strip(" «»\"'").split()
    if len(cparts) == 2 and cparts[0].lower() in ("отменить", "отмена", "cancel", "repeal") and cparts[1].isdigit():
        fac, mem, ok = await faction_actor(b, c.uid, "decree", direction="gov")
        if not fac or fac["direction"] != "gov" or not ok:
            return await c.reply("❌ Отменять указы может лидер правительства (ранг 10) и владелец.")
        num = int(cparts[1])
        row = await b.db.q1("SELECT * FROM pch_decrees WHERE faction_id=? AND num=?", (fac["id"], num))
        if not row:
            cnt = int(fac.get("decree_count") or 0)
            return await c.reply(f"❌ Указа №{num} нет в архиве. Всего указов: {cnt}.")
        if row.get("repealed"):
            return await c.reply(f"❌ Указ №{num} уже отменён.")
        await b.db.x("UPDATE pch_decrees SET repealed=1 WHERE faction_id=? AND num=?", (fac["id"], num))
        await b.log_a(c.uid, "decree_repeal", fac["id"], f"указ №{num} отменён")
        return await c.reply(f"✅ Указ №{num} отменён. Он остаётся в архиве с пометкой «отменён»: /указ {num}")
    # /указ восстановить <номер> <текст> — вернуть полный текст старого указа в архив
    parts = raw.strip(" «»\"'").split(None, 2)
    if len(parts) >= 3 and parts[0].lower() in ("восстановить", "заполнить", "restore") and parts[1].isdigit():
        fac, mem, ok = await faction_actor(b, c.uid, "decree", direction="gov")
        if not fac or fac["direction"] != "gov" or not ok:
            return await c.reply("❌ Восстанавливать тексты указов может лидер правительства (ранг 10) и владелец.")
        num = int(parts[1])
        row = await b.db.q1("SELECT * FROM pch_decrees WHERE faction_id=? AND num=?", (fac["id"], num))
        cnt = int(fac.get("decree_count") or 0)
        if not row and num > cnt:
            return await c.reply(f"❌ Указа №{num} ещё не было: всего издано {cnt}.")
        text = parts[2].strip(" «»\"'")
        if not text:
            return await c.reply("❗ Укажите текст: /указ восстановить <номер> «текст»")
        if row:
            await b.db.x("UPDATE pch_decrees SET text=? WHERE faction_id=? AND num=?", (text, fac["id"], num))
        else:
            await b.db.x("INSERT OR IGNORE INTO pch_decrees(faction_id,num,text,author_id,author_name,ts) VALUES(?,?,?,?,?,?)",
                         (fac["id"], num, text, c.uid, "", 0))
        await b.log_a(c.uid, "decree_restore", fac["id"], f"указ №{num}: {text[:80]}")
        return await c.reply(f"✅ Текст указа №{num} сохранён в архив. Смотреть: /указ {num}")
    text = _clean_phrase(c.raw)
    # /указ <номер> — посмотреть указ из архива (доступно всем игрокам)
    if text.isdigit():
        fac = await decree_faction(b, c.uid)
        if not fac:
            return await c.reply("❌ Правительство ещё не создано — указов нет.")
        num = int(text)
        row = await b.db.q1("SELECT * FROM pch_decrees WHERE faction_id=? AND num=?", (fac["id"], num))
        cnt = int(fac.get("decree_count") or 0)
        if not row:
            return await c.reply(f"❌ Указа №{num} нет. Всего указов: {cnt}. Список: /указы")
        disp = row.get("text") or DECREE_PLACEHOLDER
        sender = row.get("author_name") or ""
        if not sender and row.get("author_id"):
            u = await b.db.q1("SELECT name FROM users WHERE id=?", (row["author_id"],))
            sender = (u or {}).get("name") or ""
        img = decree_image(disp, fac["name"], sender, num, ts=row.get("ts") or 0, repealed=bool(row.get("repealed")))
        msg = f"📜 УКАЗ №{num} · [{fac['name']}]\n{disp}" + (f"\n— {sender}" if sender else "")
        if row.get("repealed"):
            msg += "\n\n⚠ Указ отменён."
        return await c.reply(msg, img_data=img)
    fac, mem, ok = await faction_actor(b, c.uid, "decree", direction="gov")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции. Посмотреть архив указов: /указы")
    if fac["direction"] != "gov":
        return await c.reply("❌ Указы может издавать только фракция «Правительство». Архив: /указы")
    if not ok:
        return await c.reply("❌ Указы может издавать лидер правительства (ранг 10) и владелец. Архив: /указы")
    if not text:
        return await c.reply("❗ Издать указ: /указ «текст» (до 300 символов) · Посмотреть по номеру: /указ <номер> · Все указы: /указы")
    if len(text) > 300:
        return await c.reply(f"❌ Текст указа слишком длинный: {len(text)} символов. Максимум — 300, сократите текст.")
    sender = (c.u or {}).get("name") or (await b.user(c.uid))["name"]
    await b.db.x("UPDATE pch_factions SET decree_count=COALESCE(decree_count,0)+1,updated=? WHERE id=?",
                 (now(), fac["id"]))
    row = await b.db.q1("SELECT decree_count FROM pch_factions WHERE id=?", (fac["id"],))
    number = int((row or {}).get("decree_count") or 1)
    await b.db.x("INSERT OR REPLACE INTO pch_decrees(faction_id,num,text,author_id,author_name,ts) VALUES(?,?,?,?,?,?)",
                 (fac["id"], number, text, c.uid, sender, now()))
    img = decree_image(text, fac["name"], sender, number)
    msg = f"📜 УКАЗ №{number} · [{fac['name']}]\n{text}\n— {sender}"
    b.spawn(gov_broadcast(b, msg, img_data=img))
    await b.log_a(c.uid, "decree", fac["id"], f"указ №{number}: {text[:80]}")
    return await c.reply(f"✅ Указ №{number} с фото уходит во все чаты и лички. Архив: /указы")


@command("архивуказов")
async def h_decree_archive(b, c):
    """Владелец: повторно просканировать историю бесед и догрузить тексты старых указов."""
    if c.uid != OWNER:
        return await c.reply("❌ Команда только для владельца бота.")
    b.spawn(b.restore_decrees_history())
    return await c.reply("🔎 Сканирую историю бесед в поисках старых указов. Когда найду — тексты появятся в /указ <номер> и /указы.")


@command("указы", "decrees", "ukazy")
async def h_decrees(b, c):
    """Архив указов Правительства: фото-список для всех игроков. Полный указ — /указ <номер>."""
    fac = await decree_faction(b, c.uid)
    if not fac:
        return await c.reply("❌ Правительство ещё не создано — указов нет.")
    rows = await b.db.q("SELECT * FROM pch_decrees WHERE faction_id=? ORDER BY num", (fac["id"],))
    total = max(len(rows), int(fac.get("decree_count") or 0))
    if total <= 0:
        return await c.reply(f"📜 «{fac['name']}» ещё не издавало указов.")
    head = f"📜 УКАЗЫ · [{fac['name']}] · всего: {total}\n"
    img = decree_list_image(fac["name"], rows, total)
    if img:
        return await c.reply(head + "Полный текст любого указа: /указ <номер>", img_data=img)
    lines = []
    for r in rows[-25:]:
        snippet = " ".join((r.get("text") or DECREE_PLACEHOLDER).split())
        if r.get("repealed"):
            snippet = "[отменён] " + snippet
        if len(snippet) > 54:
            snippet = snippet[:54].rstrip() + "…"
        when = dt(r["ts"])[:10] if r.get("ts") else "дата не сохранилась"
        lines.append(f"№{r['num']} — {snippet} · {when}")
    return await c.reply(head + "\n".join(lines) + "\n\nПолный текст любого указа: /указ <номер>")


@command("налог", "tax")
async def h_tax(b, c):
    fac, mem, _ = await faction_actor(b, c.uid, direction="gov")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "gov":
        return await c.reply("❌ Налоги ведёт только фракция «Правительство».")
    sub = c.args[0].lower().rstrip("%") if c.args else ""
    if sub in ("инфо", "info", "") and not (c.args and c.args[0].rstrip("%").isdigit()):
        return await c.reply(f"🏛 НАЛОГ · «{fac['name']}»\n"
                             f"Ставка: {fac.get('tax_rate') or 0}% с текущих балансов игроков\n"
                             f"💰 Казна фракции: {fm(fac.get('money') or 0)}\n"
                             f"Последний сбор: {dt(fac['tax_last'])[11:16] if fac.get('tax_last') else 'ещё не собирали'}\n"
                             "Менять ставку: /налог <0-25> · Собирать: /собратьналоги (раз в час)")
    _, _, ok = await faction_actor(b, c.uid, "tax", direction="gov")
    if not ok:
        return await c.reply("❌ Налоги может менять и собирать лидер правительства (ранг 10) и владелец.")
    if not sub.isdigit():
        return await c.reply("❗ Использование: /налог <0-25> — ставка · /налог инфо · /собратьналоги")
    rate = int(sub)
    if rate < 0 or rate > 25:
        return await c.reply("❗ Ставка налога: от 0 до 25%.")
    await b.db.x("UPDATE pch_factions SET tax_rate=?,updated=? WHERE id=?", (rate, now(), fac["id"]))
    await b.log_a(c.uid, "tax_rate", fac["id"], f"{rate}%")
    return await c.reply(f"✅ Налог фракции «{fac['name']}» установлен: {rate}%.")


@command("собратьналоги", "collecttax")
async def h_collect_tax(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "tax", direction="gov")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "gov":
        return await c.reply("❌ Налоги ведёт только фракция «Правительство».")
    if not ok:
        return await c.reply("❌ Собирать налоги может лидер правительства (ранг 10) и владелец.")
    rate = int(fac.get("tax_rate") or 0)
    if rate <= 0:
        return await c.reply("❗ Сначала установите ставку: /налог 10")
    left = (fac.get("tax_last") or 0) + 3600 - now()
    if left > 0:
        return await c.reply(f"⏳ Налоги уже собирали недавно. Следующий сбор через {fdur(left)}.")
    total = payers = 0
    for r in await b.db.q("SELECT id,money FROM users WHERE money>0 AND id!=? ORDER BY id", (OWNER,)):
        cut = int(r["money"] * rate / 100)
        if cut > 0:
            await b.db.x("UPDATE users SET money=money-? WHERE id=?", (cut, r["id"]))
            await b.ledger(r["id"], -cut, "tax")
            total += cut
            payers += 1
    await b.db.x("UPDATE pch_factions SET money=COALESCE(money,0)+?,tax_last=?,updated=? WHERE id=?",
                 (total, now(), now(), fac["id"]))
    await b.log_a(c.uid, "tax_collect", fac["id"], f"{rate}% · {total} от {payers} игроков")
    return await c.reply(f"✅ Налог {rate}% собран: {fm(total)} с {payers} игроков.\n"
                         f"💰 Казна фракции «{fac['name']}»: {fm((fac.get('money') or 0) + total)}.")


@command("амнистия", "amnesty")
async def h_amnesty(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "amnesty", direction="gov")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "gov":
        return await c.reply("❌ Амнистию может объявлять только фракция «Правительство».")
    if not ok:
        return await c.reply("❌ Амнистию может объявлять лидер правительства (ранг 10) и владелец.")
    wanted_ids = [r["user_id"] for r in await b.db.q("SELECT user_id FROM pch_wanted")]
    jailed_ids = [r["id"] for r in await b.db.q("SELECT id FROM users WHERE jail_until>?", (now(),))]
    await b.db.x("DELETE FROM pch_wanted")
    await b.db.x("UPDATE users SET jail_until=0,jail_reason='' WHERE jail_until>0")
    for uid in dict.fromkeys(wanted_ids + jailed_ids):
        await b.send(uid, "🕊 Правительство объявило амнистию: ваш розыск снят, "
                          "если вы были в тюрьме — вы освобождены.")
    await b.log_a(c.uid, "amnesty", fac["id"], f"розыск снят у {len(wanted_ids)}, освобождено {len(jailed_ids)}")
    return await c.reply(f"🕊 Амнистия объявлена правительством «{fac['name']}».\n"
                         f"Розыск снят у {len(wanted_ids)} игроков, из тюрьмы освобождено: {len(jailed_ids)}.")


@command("штраф", "fine")
async def h_fine(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "fine", direction="police")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "police":
        return await c.reply("❌ Штрафы может выписывать только фракция «Правоохранительные органы».")
    if not ok:
        return await c.reply("❌ /штраф доступно полиции с ранга 3 (право fine) и выше.")
    tid, rest = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите нарушителя и сумму: /штраф @user 5000 «причина»")
    toks = rest.split()
    amt = parse_amount(toks[0], 10 ** 12) if toks else None
    if not amt:
        return await c.reply("❗ Укажите сумму штрафа: /штраф @user 5000 «причина» (можно 5к, 2кк)")
    reason = _clean_phrase(" ".join(toks[1:])) or "без причины"
    if tid == c.uid:
        return await c.reply("❌ Себя штрафовать не нужно.")
    if tid == OWNER:
        return await c.reply("❌ Владельца бота штрафовать нельзя.")
    tu = await b.user(tid)
    actual = min(int(amt), int(tu["money"] or 0))
    if actual <= 0:
        return await c.reply("❌ У этого игрока нет мёда для штрафа.")
    await b.db.x("UPDATE users SET money=money-? WHERE id=?", (actual, tid))
    await b.ledger(tid, -actual, "fine")
    await b.db.x("UPDATE pch_factions SET money=COALESCE(money,0)+?,updated=? WHERE id=?",
                 (actual, now(), fac["id"]))
    names, lns = await _fac_names(b, [c.uid, tid])
    img = fine_image(names.get(tid, ""), actual, reason, names.get(c.uid, ""), fac["name"])
    note = "" if actual >= amt else f" (у игрока хватило только на {fm(actual)})"
    text = f"🧾 Сотрудник {lns.get(c.uid, '')} выписал штраф {lns.get(tid, '')}: {fm(actual)}{note}\nПричина: {reason}"
    await c.reply(text, img_data=img)
    await b.send(tid, f"🧾 Вам выписан штраф: {fm(actual)}\nПричина: {reason}\n"
                     f"Сотрудник: {names.get(c.uid, '')} · фракция «{fac['name']}». Деньги ушли в казну фракции.",
                 img_data=img)
    await b.log_a(c.uid, "fine", tid, f"{actual}: {reason}")
    return None


@command("освободить", "release")
async def h_release(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "release", direction="police")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "police":
        return await c.reply("❌ Освобождать из тюрьмы может только фракция «Правоохранительные органы».")
    if not ok:
        return await c.reply("❌ Освобождать может полиция с ранга 8 (право release) и выше.")
    tid, _ = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите заключённого: /освободить @user")
    await faction_release(b, tid)
    tu = await b.db.q1("SELECT jail_until FROM users WHERE id=?", (tid,))
    if not tu or not tu.get("jail_until") or tu["jail_until"] <= now():
        return await c.reply("❌ Этот игрок сейчас не в тюрьме.")
    names, lns = await _fac_names(b, [c.uid, tid])
    await b.db.x("UPDATE users SET jail_until=0,jail_reason='' WHERE id=?", (tid,))
    await b.send(tid, f"🔓 Сотрудник {names.get(c.uid, '')} освободил вас из тюрьмы досрочно. "
                     f"Розыск при этом сохраняется — будьте осторожны.")
    await b.log_a(c.uid, "jail_release", tid, f"досрочно, фракция {fac['name']}")
    return await c.reply(f"🔓 {lns.get(tid, 'Игрок')} освобождён из тюрьмы досрочно. Розыск сохраняется.")


@command("снятьрозыск", "unwanted")
async def h_unwanted(b, c):
    fac, mem, ok = await faction_actor(b, c.uid, "unwanted", direction="police")
    if not fac:
        return await c.reply("❌ Вы не состоите во фракции.")
    if fac["direction"] != "police":
        return await c.reply("❌ Розыск может снимать только фракция «Правоохранительные органы».")
    if not ok:
        return await c.reply("❌ Снимать розыск может полиция с ранга 7 (право unwanted) и выше.")
    tid, _ = await b.target(c)
    if not tid or tid <= 0:
        return await c.reply("❗ Укажите игрока: /снятьрозыск @user")
    w = await b.db.q1("SELECT * FROM pch_wanted WHERE user_id=?", (tid,))
    if not w:
        return await c.reply("❌ У этого игрока нет розыска.")
    await b.db.x("DELETE FROM pch_wanted WHERE user_id=?", (tid,))
    names, lns = await _fac_names(b, [c.uid, tid])
    await b.send(tid, f"⭐ Сотрудник {names.get(c.uid, '')} снял с вас розыск ({w['stars']}★).")
    await b.log_a(c.uid, "unwanted", tid, f"было {w['stars']}★")
    return await c.reply(f"✅ Розыск {lns.get(tid, 'игрока')} ({w['stars']}★) снят.")


@command("новость", "news")
async def h_news(b, c):
    return await _news_broadcast(b, c, urgent=False)


@command("эфир", "efir")
async def h_urgent_news(b, c):
    return await _news_broadcast(b, c, urgent=True)


async def _news_broadcast(b, c, urgent=False):
    cmdname = "/эфир" if urgent else "/новость"
    fac, mem, ok = await faction_actor(b, c.uid, "news", direction="news")
    if not fac or fac["direction"] != "news":
        if c.uid == OWNER:
            # Владелец публикует новости, даже если фракция «Новостная программа» ещё не создана:
            # раньше в этом случае он получал отказ «Вы не состоите во фракции»
            fac, ok = {"id": 0, "name": "Новостная программа", "direction": "news"}, True
        elif not fac:
            return await c.reply("❌ Вы не состоите во фракции.")
        else:
            return await c.reply("❌ Новости ведёт только фракция «Новостная программа».")
    if not ok:
        return await c.reply(f"❌ {cmdname} доступно новостной программе с ранга 5 (право news) и выше.")
    text = _clean_phrase(c.raw)
    if not text:
        return await c.reply(f"❗ Укажите текст: {cmdname} «текст»")
    sender = (c.u or {}).get("name") or (await b.user(c.uid))["name"]
    img = news_image(text, fac["name"], sender, urgent=urgent)
    tag = "СРОЧНО" if urgent else "НОВОСТИ"
    msg = f"{'🚨' if urgent else '📰'} [{tag}] [{fac['name']}] [{sender}] {text}"
    b.spawn(gov_broadcast(b, msg, img_data=img))
    await b.log_a(c.uid, "news", fac["id"], f"{tag}: {text[:80]}")
    return await c.reply(f"✅ {'Срочная новость' if urgent else 'Новость'} уходит во все чаты и лички с фото.")


@command("alog", "журнал")
async def h_alog(b, c):
    if not await b.need(c, "log"):
        return
    rows = await b.db.q("SELECT * FROM alog ORDER BY id DESC LIMIT 15")
    await c.reply("📜 Последние действия:\n" + ("\n".join(
        f"{dt(r['ts'])[:16]} · id{r['admin']} {r['action']}" + (f" → id{r['target']}" if r["target"] else "")
        + (f" ({r['info']})" if r["info"] else "") for r in rows) or "Пока пусто."))


# ── Роли админов (только владелец) ──
def norm_perms(tokens):
    perms, bad = set(), []
    for t in tokens:
        t = t.strip().lower()
        if t == "all":
            perms |= set(PERMS)
        elif t in PERMS:
            perms.add(t)
        elif t:
            bad.append(t)
    return perms, bad


@command("roles", "роли")
async def h_roles(b, c):
    if not await b.owner_only(c):
        return
    lines = [f"• {n}: {', '.join(sorted(p)) or 'без прав'}" for n, p in b.roles.items()]
    await c.reply("🎭 РОЛИ АДМИНОВ\n" + ("\n".join(lines) or "Ролей нет.") +
                  "\n\nДоступные права:\n" + "\n".join(f"{k} — {v}" for k, v in PERMS.items()) +
                  "\n\nВсе команды: /ahelp")


@command("newrole", "новаяроль")
async def h_newrole(b, c):
    if not await b.owner_only(c):
        return
    if not c.args or not re.fullmatch(r"[\w\-]{2,20}", c.args[0]):
        return await c.reply("Использование: /newrole <имя> <права через запятую или all>\n"
                             "Пример: /newrole модер kick,mute")
    name = c.args[0].lower()
    if name in b.roles:
        return await c.reply("Такая роль уже есть. Изменить права: /roleperm")
    perms, bad = norm_perms(" ".join(c.args[1:]).replace(",", " ").split())
    if bad:
        return await c.reply(f"❌ Неизвестные права: {', '.join(bad)}\nДоступно: {', '.join(PERMS)}")
    await b.db.x("INSERT INTO roles(name,perms) VALUES(?,?)", (name, ",".join(sorted(perms))))
    await b.reload_roles()
    await c.reply(f"✅ Роль «{name}» создана: {', '.join(sorted(perms)) or 'без прав'}")


@command("roleperm", "праваролей")
async def h_roleperm(b, c):
    if not await b.owner_only(c):
        return
    name = c.args[0].lower() if c.args else ""
    if name not in b.roles:
        return await c.reply("Использование: /roleperm <роль> +ban -mute kick\nРоли: /roles")
    perms = set(b.roles[name])
    for tok in " ".join(c.args[1:]).replace(",", " ").split():
        sign, p = (tok[0], tok[1:]) if tok[0] in "+-" else ("+", tok)
        add, bad = norm_perms([p])
        if bad:
            return await c.reply(f"❌ Неизвестное право: {p}\nДоступно: {', '.join(PERMS)}")
        perms = perms | add if sign == "+" else perms - add
    await b.db.x("UPDATE roles SET perms=? WHERE name=?", (",".join(sorted(perms)), name))
    await b.reload_roles()
    await c.reply(f"✅ Роль «{name}»: {', '.join(sorted(perms)) or 'без прав'}")


@command("delrole", "удалитьроль")
async def h_delrole(b, c):
    if not await b.owner_only(c):
        return
    name = c.args[0].lower() if c.args else ""
    if name not in b.roles:
        return await c.reply("Использование: /delrole <роль>")
    await b.db.x("DELETE FROM admins WHERE role=?", (name,))
    await b.db.x("DELETE FROM roles WHERE name=?", (name,))
    await b.reload_roles()
    await c.reply(f"🗑 Роль «{name}» удалена вместе с назначениями.")


@command("setadmin", "назначить")
async def h_setadmin(b, c):
    if not await b.owner_only(c):
        return
    tid, rest = await b.target(c)
    role = rest.split()[0].lower() if rest.split() else ""
    if not tid or tid <= 0 or tid == OWNER or role not in b.roles:
        return await c.reply("Использование: /setadmin @user <роль>\nРоли: /roles")
    u = await b.user(tid)
    await b.db.x("INSERT OR REPLACE INTO admins(user_id,role) VALUES(?,?)", (tid, role))
    await b.reload_roles()
    await b.log_a(c.uid, "setadmin", tid, role)
    await c.reply(f"🛡 {ln(u)} теперь админ бота с ролью «{role}».")
    await b.send(tid, f"🛡 Вам выдана роль «{role}» в боте Пчелка. Команды: /ahelp")


@command("deladmin", "снятьадмина")
async def h_deladmin(b, c):
    if not await b.owner_only(c):
        return
    tid, _ = await b.target(c)
    if not tid or tid not in b.admins:
        return await c.reply("❗ Этот пользователь не админ бота. Список: /admins")
    await b.db.x("DELETE FROM admins WHERE user_id=?", (tid,))
    await b.reload_roles()
    await b.log_a(c.uid, "deladmin", tid)
    await c.reply(f"✅ Админка у {ln(await b.user(tid))} снята.")


@command("admins", "админы")
async def h_admins(b, c):
    if not await b.owner_only(c):
        return
    lines = [f"👑 {ln(await b.user(OWNER))} — владелец"]
    for uid, role in b.admins.items():
        lines.append(f"🛡 {ln(await b.user(uid))} — {role}")
    await c.reply("👮 АДМИНЫ БОТА\n" + "\n".join(lines))


@command("репорт", "report", "жалоба")
async def h_report(b, c):
    text = c.raw.strip(" «»\"'\n")
    if len(text) < 5:
        return await c.reply("📨 Использование: /репорт «текст»\nОпишите, что случилось или о чём хотите спросить "
                             "(от 5 символов). Ответ админа придёт вам в личные сообщения.", "report")
    if len(text) > REPORT_MAX:
        return await c.reply(f"❌ Слишком длинно: максимум {REPORT_MAX} символов (у вас {len(text)}).")
    t = now()
    act = await b.db.q1("SELECT id FROM pch_reports WHERE user_id=? AND status IN ('open','taken') AND ts>?",
                        (c.uid, t - REPORT_TTL))
    if act:
        return await c.reply(f"⏳ У вас уже есть открытый репорт №{act['id']}. Дождитесь ответа — потом можно написать новый.")
    last = await b.db.q1("SELECT MAX(ts) m FROM pch_reports WHERE user_id=?", (c.uid,))
    if last and last["m"] and t - last["m"] < REPORT_COOLDOWN:
        return await c.reply(f"⏳ Не так часто. Следующий репорт через {fdur(REPORT_COOLDOWN - (t - last['m']))}.")
    rid = (await b.db.run("INSERT INTO pch_reports(user_id,text,ts) VALUES(?,?,?)", (c.uid, text, t))).last
    r = await b.db.q1("SELECT * FROM pch_reports WHERE id=?", (rid,))
    delivered = 0
    for adm in b.report_admins():
        resp = await b.send(adm, await b.render_report(r, adm), "report", take_kb(rid))
        if resp:
            delivered += 1
            await b.db.x("INSERT OR REPLACE INTO pch_report_msgs(report_id,peer_id,msg_id) VALUES(?,?,?)",
                         (rid, adm, msg_id(resp)))
    if not delivered:
        await b.db.x("DELETE FROM pch_reports WHERE id=?", (rid,))
        return await c.reply("⚠️ Сейчас некому принять репорт. Попробуйте чуть позже.")
    log.info("репорт №%s от id%s → админов: %s", rid, c.uid, delivered)
    await c.reply(f"📨 Репорт №{rid} отправлен администрации.\nОтвет придёт вам в личные сообщения."
                  + ("\n💡 Чтобы ответ дошёл, напишите боту в ЛС любое сообщение." if c.chat else ""), "report")


async def dm_only(c):
    if c.chat:
        await c.reply("🔒 Репорты обрабатываются только в личных сообщениях с ботом.")
        return False
    return True


@command("репорты", "reports")
async def h_reports(b, c):
    if not await b.need(c, "reports") or not await dm_only(c):
        return
    opn = await b.db.q("SELECT id,user_id,text,ts FROM pch_reports WHERE status='open' ORDER BY id LIMIT 15")
    mine = await b.db.q("SELECT id FROM pch_reports WHERE status='taken' AND admin=? ORDER BY id", (c.uid,))
    lines = ["📋 РЕПОРТЫ", "━━━━━━━━━━━━━━", f"🟢 Ждут принятия: {len(opn)}"]
    lines += [f"№{r['id']} · {dt(r['ts'])[:5]} · id{r['user_id']} · «{r['text'][:50]}{'…' if len(r['text']) > 50 else ''}»"
              for r in opn]
    if opn:
        lines.append("Принять: /принять N")
    lines.append(f"🟡 Принято вами: {', '.join('№' + str(r['id']) for r in mine) or 'нет'}")
    if mine:
        lines.append("Ответить: /ответ #N «текст»")
    await c.reply("\n".join(lines), "report")


@command("принять", "accept")
async def h_accept(b, c):
    if not await b.need(c, "reports") or not await dm_only(c):
        return
    m = re.search(r"\d+", c.raw)
    if not m:
        return await c.reply("Использование: /принять 12 (номер репорта)")
    st, r = await b.take_report(int(m[0]), c.uid)
    if st == "ok":
        await c.reply(f"✅ Репорт №{r['id']} принят. Ответьте: /ответ #{r['id']} «текст»")
        return await b.refresh_report(r["id"])
    await c.reply({"mine": "Вы уже приняли этот репорт.", "taken": "🔒 Репорт уже принят другим админом.",
                   "closed": "Репорт уже закрыт.", "none": "Репорт с таким номером не найден."}[st])


@command("ответ", "answer")
async def h_answer(b, c):
    if not await b.need(c, "reports") or not await dm_only(c):
        return
    text, rid = c.raw, None
    m = re.match(r"[#№]\s*(\d+)\s*(.*)$", text, re.S)
    if m:
        rid, text = int(m[1]), m[2]
    text = text.strip(" «»\"'\n")
    mine = await b.db.q("SELECT * FROM pch_reports WHERE status='taken' AND admin=? ORDER BY id", (c.uid,))
    if not mine:
        return await c.reply("У вас нет принятых репортов. Принять: кнопка под репортом или /принять N.")
    if rid:
        r = next((x for x in mine if x["id"] == rid), None)
        if not r:
            return await c.reply(f"Репорт №{rid} не принят вами (или уже закрыт). Ваши: "
                                 + ", ".join(f"№{x['id']}" for x in mine))
    elif len(mine) == 1:
        r = mine[0]
    else:
        return await c.reply("У вас несколько принятых репортов, укажите номер: /ответ #N «текст»\nВаши: "
                             + ", ".join(f"№{x['id']}" for x in mine))
    if len(text) < 2:
        return await c.reply(f"Использование: /ответ #{r['id']} «текст ответа»")
    # сначала закрываем (защита от двойного ответа), потом доставляем; не доставили — возвращаем в работу
    if not await b.db.x("UPDATE pch_reports SET status='closed',answer=?,closed_ts=? WHERE id=? AND status='taken' AND admin=?",
                        (text, now(), r["id"], c.uid)):
        return await c.reply("❌ Репорт уже закрыт.")
    ok = await b.send(r["user_id"], f"📩 Ответ администрации на ваш репорт №{r['id']}\n━━━━━━━━━━━━━━\n"
                                    f"❓ Ваш вопрос: «{r['text'][:300]}»\n💬 Ответ: {text}\n━━━━━━━━━━━━━━\n"
                                    f"Репорт закрыт. Остались вопросы — отправьте новый: /репорт «текст»", "report")
    if not ok:
        await b.db.x("UPDATE pch_reports SET status='taken',answer=NULL,closed_ts=0 WHERE id=? AND status='closed' AND admin=?",
                     (r["id"], c.uid))
        return await c.reply("⚠️ Не удалось доставить: игрок не писал боту в личку или закрыл сообщения. "
                             "Репорт остался у вас — попросите его написать боту и повторите /ответ.")
    await b.log_a(c.uid, "report_answer", r["user_id"], f"№{r['id']}")
    await c.reply(f"✅ Ответ отправлен, репорт №{r['id']} закрыт.")
    await b.refresh_report(r["id"])


# ═════════════════════════ Одежда ═════════════════════════
CLOTH_TYPES = {"shirt": ("👕", "Футболка"), "pants": ("👖", "Штаны"),
               "shoes": ("👟", "Кроссовки"), "accessory": ("🕶", "Аксессуар")}
TYPE_ORDER = ("shirt", "pants", "shoes", "accessory")
TYPE_WORDS = {
    "аксессуар": "accessory", "аксессуары": "accessory", "акс": "accessory", "accessory": "accessory",
    "футболка": "shirt", "футболки": "shirt", "майка": "shirt", "tshirt": "shirt", "t-shirt": "shirt", "shirt": "shirt",
    "штаны": "pants", "брюки": "pants", "pants": "pants",
    "кроссовки": "shoes", "кроссы": "shoes", "обувь": "shoes", "shoes": "shoes", "sneakers": "shoes",
}
NAME_RE = re.compile(r"[\w .\-+&!]{2,30}")
SHOP_PAGE, WARDROBE_PAGE = 6, 15
TYPES_HINT = "аксессуар, футболка, штаны, кроссовки"


def cname(r):
    return f"{CLOTH_TYPES[r['type']][0]} {r['name']}"


def type_of(word):
    return TYPE_WORDS.get((word or "").lower().strip(" «»\"'"))


def clean(text):
    return (text or "").strip(" «»\"'\n")


async def find_thing(b, text):
    """Вещь или сет по номеру/названию. «сет 2» и «сет Гта 6» — это сет. → (вид, строка или None)."""
    t = clean(text)
    m = re.fullmatch(r"(?:сет|set)\s+(.+)", t, re.I)
    kind, q = ("set", clean(m[1]).lstrip("#№")) if m else ("item", t.lstrip("#№"))
    tbl = "pch_sets" if kind == "set" else "pch_clothes"
    if not q:
        return kind, None
    if q.isdigit():
        return kind, await b.db.q1(f"SELECT * FROM {tbl} WHERE id=?", (int(q),))
    return kind, await b.db.q1(f"SELECT * FROM {tbl} WHERE key=?", (q.lower(),))


async def set_members(b, set_id):
    return await b.db.q("SELECT c.* FROM pch_set_items si JOIN pch_clothes c ON c.id=si.item_id "
                        "WHERE si.set_id=? ORDER BY c.id", (set_id,))


async def thing_items(b, kind, row):
    return await set_members(b, row["id"]) if kind == "set" else [row]


async def give_items(b, uid, item_ids):
    n = 0
    for i in item_ids:
        n += await b.db.x("INSERT OR IGNORE INTO pch_inventory(user_id,item_id,ts) VALUES(?,?,?)", (uid, i, now()))
    return n


# ── владелец: вещи ──
@command("newcloth", "создатьодежду")
async def h_newcloth(b, c):
    if not await b.need(c, "clothes"):
        return
    a = c.args
    t = type_of(a[0]) if a else None
    name = clean(c.raw.split(None, 1)[1]) if len(a) > 1 else ""
    if not t or not NAME_RE.fullmatch(name):
        return await c.reply(f"👕 Использование: /newcloth <тип> <название>\nТипы: {TYPES_HINT}\n"
                             f"Пример: /newcloth футболка Лого Гта 6\nНазвание: 2–30 символов.")
    if await b.db.q1("SELECT 1 x FROM pch_clothes WHERE key=?", (name.lower(),)):
        return await c.reply("❌ Одежда с таким названием уже есть.")
    rid = (await b.db.run("INSERT INTO pch_clothes(name,key,type,ts) VALUES(?,?,?,?)", (name, name.lower(), t, now()))).last
    await b.log_a(c.uid, "newcloth", 0, f"№{rid} {name}")
    e, tn = CLOTH_TYPES[t]
    await c.reply(f"✅ Создано: {e} №{rid} «{name}» ({tn})\n"
                  f"Выдать: /giveclothes {rid} @user | всем | подписчикам | лайки <ссылка>\n"
                  f"В сет: /сет добавить <№ сета> {rid}\nВ магазин: /shopadd {rid} <цена> [кол-во]")


@command("clothlist", "списокодежды")
async def h_clothlist(b, c):
    if not await b.need(c, "clothes"):
        return
    rows = await b.db.q("SELECT c.id,c.type,c.name,(SELECT COUNT(*) FROM pch_inventory i WHERE i.item_id=c.id) n,"
                        "(SELECT COUNT(*) FROM pch_shop s WHERE s.kind='item' AND s.ref=c.id) sh "
                        "FROM pch_clothes c ORDER BY c.id LIMIT 80")
    if not rows:
        return await c.reply("👕 Одежды пока нет. Создать: /newcloth <тип> <название>")
    await c.reply("👕 ВСЯ ОДЕЖДА\n━━━━━━━━━━━━━━\n" + "\n".join(
        f"№{r['id']} · {cname(r)} · у {r['n']} чел.{' · 🛍 в магазине' if r['sh'] else ''}" for r in rows)
        + "\n━━━━━━━━━━━━━━\nСеты: /сет список")


@command("delcloth", "удалитьодежду")
async def h_delcloth(b, c):
    if not await b.need(c, "clothes"):
        return
    a = c.args
    ok = bool(a) and a[-1].lower() in ("да", "yes")
    kind, row = await find_thing(b, " ".join(a[:-1] if ok else a)) if a else ("item", None)
    if kind != "item" or not row:
        return await c.reply("Использование: /delcloth <номер или название>")
    n = (await b.db.q1("SELECT COUNT(*) n FROM pch_inventory WHERE item_id=?", (row["id"],)))["n"]
    if not ok:
        return await c.reply(f"⚠️ Удалить {cname(row)}? Она пропадёт у {n} чел., из сетов и магазина.\n"
                             f"Подтвердите: /delcloth {row['id']} да")
    for q in ("DELETE FROM pch_inventory WHERE item_id=?", "DELETE FROM pch_worn WHERE item_id=?",
              "DELETE FROM pch_set_items WHERE item_id=?", "DELETE FROM pch_shop WHERE kind='item' AND ref=?",
              "DELETE FROM pch_clothes WHERE id=?"):
        await b.db.x(q, (row["id"],))
    await b.log_a(c.uid, "delcloth", 0, f"№{row['id']} {row['name']}")
    await c.reply(f"🗑 Удалено: {cname(row)} (было у {n} чел.)")


# ── владелец: выдача ──
GIVE_USAGE = ("🎁 Использование: /giveclothes <вещь или сет> <кому>\n"
              "Вещь — номер или название, сет — «сет 2» или «сет Гта 6».\n"
              "Кому: @user · всем · подписчикам · лайки <ссылка на пост>\n"
              "Примеры:\n/giveclothes 5 @user\n/giveclothes сет 1 всем\n/giveclothes 5 лайки https://vk.com/wall-123_45")


@command("giveclothes", "выдатьодежду")
async def h_giveclothes(b, c):
    if not await b.need(c, "clothes"):
        return
    raw = c.raw.strip()
    whom, arg, thing = None, None, raw
    m = re.search(r"(?:^|\s)(?:лайки|лайк|likes)\s+(\S+)\s*$", raw, re.I)
    if m:
        lm = re.search(r"wall(-?\d+)_(\d+)", m[1])
        if not lm:
            return await c.reply("❌ Не понял ссылку на пост. Нужна такая: https://vk.com/wall-123456_789")
        whom, arg, thing = "likes", (int(lm[1]), int(lm[2])), raw[:m.start()]
    elif re.search(r"(?:^|\s)(?:всем|all)\s*$", raw, re.I):
        whom, thing = "all", re.sub(r"(?:^|\s)(?:всем|all)\s*$", "", raw, flags=re.I)
    elif re.search(r"(?:^|\s)(?:подписчикам|подписчики|subs)\s*$", raw, re.I):
        whom, thing = "subs", re.sub(r"(?:^|\s)(?:подписчикам|подписчики|subs)\s*$", "", raw, flags=re.I)
    else:
        tid, thing = await b.target(c, raw)
        if not tid or tid <= 0:
            return await c.reply(GIVE_USAGE)
        whom, arg = "user", tid
    kind, row = await find_thing(b, thing)
    if not row:
        return await c.reply("❌ Не нашёл такую вещь или сет. Список: /clothlist, /сет список\n\n" + GIVE_USAGE)
    items = await thing_items(b, kind, row)
    if not items:
        return await c.reply("❌ В этом сете пока нет вещей.")
    label = f"сет «{row['name']}»" if kind == "set" else cname(row)
    ids = [i["id"] for i in items]
    if whom == "user":
        u = await b.user(arg)
        n = await give_items(b, arg, ids)
        await b.log_a(c.uid, "giveclothes", arg, f"{label}: +{n}")
        await c.reply(f"✅ Выдано: {label} → {ln(u)}\n🎁 Новых вещей: {n} из {len(ids)}"
                      + ("" if n else " (у игрока всё это уже есть)"))
        if n:
            await b.send(arg, f"🎁 Вам выдана одежда: {label}\nГардероб: /гардероб", "wardrobe")
        return
    if b.granting:
        return await c.reply("⏳ Другая массовая выдача ещё идёт, дождитесь отчёта.")
    b.granting = True
    b.spawn(b.mass_grant(c.uid, label, ids, whom, arg))
    await c.reply(f"⏳ Выдаю {label} {'всем зарегистрированным' if whom == 'all' else 'подписчикам' if whom == 'subs' else 'поставившим лайк на пост'}. "
                  f"Пришлю отчёт, когда закончу.")


# ── владелец: сеты ──
@command("сет", "set", "сеты")
async def h_set(b, c):
    if not await b.need(c, "clothes"):
        return
    a = c.args
    sub = a[0].lower() if a else ""
    rest = clean(c.raw.split(None, 1)[1]) if len(a) > 1 else ""
    nums = [int(x.lstrip("#№")) for x in a[1:] if x.lstrip("#№").isdigit()]
    if sub in ("создать", "create"):
        if not NAME_RE.fullmatch(rest):
            return await c.reply("Использование: /сет создать <название>\nПример: /сет создать Гта 6")
        if await b.db.q1("SELECT 1 x FROM pch_sets WHERE key=?", (rest.lower(),)):
            return await c.reply("❌ Сет с таким названием уже есть.")
        sid = (await b.db.run("INSERT INTO pch_sets(name,key,ts) VALUES(?,?,?)", (rest, rest.lower(), now()))).last
        await b.log_a(c.uid, "newset", 0, f"№{sid} {rest}")
        return await c.reply(f"✅ Сет №{sid} «{rest}» создан.\nДобавить вещи: /сет добавить {sid} <№ вещи> <№ вещи> …")
    if sub in ("добавить", "add", "убрать", "remove"):
        adding = sub in ("добавить", "add")
        if len(nums) < 2:
            return await c.reply(f"Использование: /сет {sub} <№ сета> <№ вещи> [<№ вещи> …]\nНомера: /сет список, /clothlist")
        st = await b.db.q1("SELECT * FROM pch_sets WHERE id=?", (nums[0],))
        if not st:
            return await c.reply(f"❌ Сета №{nums[0]} нет. Список: /сет список")
        done, bad = [], []
        for i in nums[1:]:
            it = await b.db.q1("SELECT * FROM pch_clothes WHERE id=?", (i,))
            if not it:
                bad.append(i)
            elif adding:
                await b.db.x("INSERT OR IGNORE INTO pch_set_items(set_id,item_id) VALUES(?,?)", (st["id"], i))
                done.append(cname(it))
            else:
                await b.db.x("DELETE FROM pch_set_items WHERE set_id=? AND item_id=?", (st["id"], i))
                done.append(cname(it))
        mem = await set_members(b, st["id"])
        dup = [CLOTH_TYPES[t][1] for t in TYPE_ORDER if sum(m["type"] == t for m in mem) > 1]
        await b.log_a(c.uid, "setadd" if adding else "setremove", 0, f"сет №{st['id']}: {', '.join(done)}")
        return await c.reply(f"{'✅ Добавлено' if adding else '➖ Убрано'} в сете «{st['name']}»: {', '.join(done) or 'ничего'}"
                             + (f"\n❌ Нет вещей с номерами: {', '.join(map(str, bad))}" if bad else "")
                             + f"\n🎒 Теперь в сете ({len(mem)}): {', '.join(cname(m) for m in mem) or 'пусто'}"
                             + (f"\n⚠️ Несколько вещей одного типа ({', '.join(dup)}): при надевании сета останется одна." if dup else ""))
    if sub in ("удалить", "delete"):
        st = await b.db.q1("SELECT * FROM pch_sets WHERE id=?", (nums[0],)) if nums else None
        if not st:
            return await c.reply("Использование: /сет удалить <№ сета>")
        for q in ("DELETE FROM pch_set_items WHERE set_id=?", "DELETE FROM pch_shop WHERE kind='set' AND ref=?",
                  "DELETE FROM pch_sets WHERE id=?"):
            await b.db.x(q, (st["id"],))
        await b.log_a(c.uid, "delset", 0, f"№{st['id']} {st['name']}")
        return await c.reply(f"🗑 Сет «{st['name']}» удалён (из магазина тоже). Вещи у игроков остались.")
    sets = await b.db.q("SELECT * FROM pch_sets ORDER BY id LIMIT 40")
    if not sets:
        return await c.reply("🎒 Сетов пока нет.\n/сет создать <название> — создать\n/сет добавить <№ сета> <№ вещи> … — наполнить\n"
                             "/сет убрать <№ сета> <№ вещи> · /сет удалить <№ сета>")
    out = ["🎒 СЕТЫ", "━━━━━━━━━━━━━━"]
    for st in sets:
        mem = await set_members(b, st["id"])
        out.append(f"№{st['id']} «{st['name']}»: {', '.join(cname(m) for m in mem) or 'пусто'}")
    await c.reply("\n".join(out) + "\n━━━━━━━━━━━━━━\n/сет создать · добавить · убрать · удалить")


# ── владелец: магазин ──
def thing_ref(args):
    """Разбор «5» или «сет 1» → (вид, номер) либо (None, None); остаток аргументов."""
    a = list(args)
    kind = "item"
    if a and a[0].lower() in ("сет", "set"):
        kind, a = "set", a[1:]
    if not a or not a[0].lstrip("#№").isdigit():
        return None, None, a
    return kind, int(a[0].lstrip("#№")), a[1:]


@command("shopadd", "выставить")
async def h_shopadd(b, c):
    if not await b.need(c, "clothes"):
        return
    kind, ref, rest = thing_ref(c.args)
    usage = ("🛍 Использование: /shopadd <№ вещи | сет № сета> <цена> [количество]\n"
             "Количество 0 или не указано — без ограничений.\nПримеры: /shopadd 5 25000 100 · /shopadd сет 1 150к 0")
    price = parse_amount(rest[0]) if rest else None
    if not ref or not price or len(rest) > 2 or (len(rest) == 2 and not rest[1].isdigit()):
        return await c.reply(usage)
    qty = int(rest[1]) if len(rest) == 2 else 0
    if kind == "set":
        row = await b.db.q1("SELECT * FROM pch_sets WHERE id=?", (ref,))
        if row and not await set_members(b, ref):
            return await c.reply("❌ Сет пуст: сначала добавьте вещи (/сет добавить).")
        title = f"🎒 сет «{row['name']}»" if row else ""
    else:
        row = await b.db.q1("SELECT * FROM pch_clothes WHERE id=?", (ref,))
        title = cname(row) if row else ""
    if not row:
        return await c.reply("❌ Такой вещи/сета нет. Список: /clothlist, /сет список")
    old = await b.db.q1("SELECT id FROM pch_shop WHERE kind=? AND ref=?", (kind, ref))
    if old:
        await b.db.x("UPDATE pch_shop SET price=?,stock=?,unlimited=? WHERE id=?", (price, qty, 0 if qty else 1, old["id"]))
    else:
        await b.db.x("INSERT INTO pch_shop(kind,ref,price,stock,unlimited,ts) VALUES(?,?,?,?,?,?)",
                     (kind, ref, price, qty, 0 if qty else 1, now()))
    await b.log_a(c.uid, "shopadd", 0, f"{kind} №{ref}: {price}, кол-во {qty}")
    await c.reply(f"🛍 {'Обновлено' if old else 'Выставлено'} в магазине: {title}\n"
                  f"💰 Цена: {fm(price)} · 📦 В наличии: {'без ограничений' if not qty else qty}\nМагазин: /магазин")


@command("shopdel", "убратьизмагазина")
async def h_shopdel(b, c):
    if not await b.need(c, "clothes"):
        return
    kind, ref, _ = thing_ref(c.args)
    if not ref:
        return await c.reply("Использование: /shopdel <№ вещи | сет № сета>")
    if not await b.db.x("DELETE FROM pch_shop WHERE kind=? AND ref=?", (kind, ref)):
        return await c.reply("❌ Этого нет в магазине. Посмотреть: /магазин")
    await b.log_a(c.uid, "shopdel", 0, f"{kind} №{ref}")
    await c.reply(f"✅ {'Сет' if kind == 'set' else 'Вещь'} №{ref} убран(а) из магазина. У игроков, что уже купили, остаётся.")


# ── игроки: магазин, покупка ──
async def shop_data(b):
    clothes = {r["id"]: r for r in await b.db.q("SELECT * FROM pch_clothes")}
    sets = {r["id"]: r for r in await b.db.q("SELECT * FROM pch_sets")}
    mem = defaultdict(list)
    for r in await b.db.q("SELECT set_id,item_id FROM pch_set_items ORDER BY item_id"):
        mem[r["set_id"]].append(r["item_id"])
    return clothes, sets, mem


def entry_items(e, clothes, sets, mem):
    """(название, список вещей) для позиции магазина; None — позиция битая (вещь/сет удалены)."""
    if e["kind"] == "item":
        it = clothes.get(e["ref"])
        return (cname(it), [it["id"]]) if it else None
    st = sets.get(e["ref"])
    return (f"🎒 СЕТ «{st['name']}»", mem.get(st["id"], [])) if st else None


async def render_shop(b, uid, page):
    clothes, sets, mem = await shop_data(b)
    owned = {r["item_id"] for r in await b.db.q("SELECT item_id FROM pch_inventory WHERE user_id=?", (uid,))}
    adm = b.can(uid, "clothes")
    entries = []  # (блок текста, id покупки или None)
    for e in await b.db.q("SELECT * FROM pch_shop ORDER BY id"):
        d = entry_items(e, clothes, sets, mem)
        if not d:
            continue
        title, ids = d
        have = bool(ids) and all(i in owned for i in ids)
        out = not e["unlimited"] and e["stock"] <= 0
        stock = "без ограничений" if e["unlimited"] else ("❌ распродано" if out else f"осталось {e['stock']}")
        lines = [f"№{e['id']} · {title} — {fm(e['price'])}",
                 f"     📦 {stock}{' · ✅ у вас есть' if have else ''}"
                 + (f" · продано {e['sold']} · {'сет' if e['kind'] == 'set' else 'вещь'} №{e['ref']}" if adm else "")]
        if e["kind"] == "set":
            lines.append("     └ " + (", ".join(cname(clothes[i]) for i in ids if i in clothes) or "пусто"))
        entries.append(("\n".join(lines), None if (have or out) else e["id"]))
    if not entries:
        return "🛍 Магазин пока пуст. Загляните позже!", None
    pages = (len(entries) + SHOP_PAGE - 1) // SHOP_PAGE
    page = min(max(page, 1), pages)
    chunk = entries[(page - 1) * SHOP_PAGE: page * SHOP_PAGE]
    text = (f"🛍 МАГАЗИН ОДЕЖДЫ · стр. {page}/{pages}\n━━━━━━━━━━━━━━\n" + "\n".join(t for t, _ in chunk)
            + "\n━━━━━━━━━━━━━━\nКупить можно кнопкой ниже или: /купить N · Гардероб: /гардероб"
            + (f"\nДальше: /магазин {page + 1}" if page < pages else ""))
    rows = []
    buyable = [i for _, i in chunk if i]
    for k in range(0, len(buyable), 2):
        rows.append([(f"🛍 Купить №{i}", {"cmd": "buy", "id": i, "page": page}, "primary") for i in buyable[k:k + 2]])
    nav = []
    if page > 1:
        nav.append(("⬅️ Назад", {"cmd": "shop", "page": page - 1}, "secondary"))
    if page < pages:
        nav.append(("Вперёд ➡️", {"cmd": "shop", "page": page + 1}, "secondary"))
    if nav:
        rows.append(nav)
    return text, (ikb(rows) if rows else None)


@command("магазин", "shop")
async def h_shop(b, c):
    page = int(c.args[0]) if c.args and c.args[0].isdigit() else 1
    text, kb = await render_shop(b, c.uid, page)
    await c.reply(text, "shop", ikb=kb)


async def do_buy(b, uid, shop_id, confirm=False):
    e = await b.db.q1("SELECT * FROM pch_shop WHERE id=?", (shop_id,))
    clothes, sets, mem = await shop_data(b)
    d = entry_items(e, clothes, sets, mem) if e else None
    if not d:
        return "❌ Такой позиции нет в магазине. Список: /магазин"
    title, ids = d
    if not ids:
        return "❌ Этот сет пока пуст — купить нельзя."
    owned = {r["item_id"] for r in await b.db.q("SELECT item_id FROM pch_inventory WHERE user_id=?", (uid,))}
    mine = [i for i in ids if i in owned]
    if len(mine) == len(ids):
        return "✅ Всё это у вас уже есть. Гардероб: /гардероб"
    if mine and not confirm:
        return (f"⚠️ У вас уже есть часть вещей: {', '.join(cname(clothes[i]) for i in mine)}.\n"
                f"Цена не меняется ({fm(e['price'])}). Если всё равно хотите купить, напишите: /купить {e['id']} да")
    # забираем штуку из наличия атомарно, потом списываем деньги; не хватило денег — возвращаем штуку
    if not await b.db.x("UPDATE pch_shop SET stock=CASE WHEN unlimited=1 THEN stock ELSE stock-1 END,sold=sold+1 "
                        "WHERE id=? AND (unlimited=1 OR stock>0)", (e["id"],)):
        return "❌ Распродано! Загляните позже."
    if not await b.spend(uid, e["price"]):
        await b.db.x("UPDATE pch_shop SET stock=CASE WHEN unlimited=1 THEN stock ELSE stock+1 END,sold=sold-1 WHERE id=?", (e["id"],))
        return f"❌ Не хватает мёда: нужно {fm(e['price'])}, у вас {fm(await b.balance(uid))}"
    await b.record_spend(uid, e["price"], f"shop_buy:{e['id']}")
    await b.quest_progress(uid, "buy")
    await give_items(b, uid, ids)
    extra = await b.grant_ach(uid, "shop1")
    return (f"🛍 Куплено: {title} за {fm(e['price'])}\n💰 Баланс: {fm(await b.balance(uid))}\n"
            f"Надеть: /надеть {ids[0] if e['kind'] == 'item' else 'сет ' + str(e['ref'])}{extra}")


@command("купить", "buy")
async def h_buy(b, c):
    m = re.search(r"\d+", c.raw)
    if not m:
        return await c.reply("Использование: /купить N (номер из /магазин)")
    text = await do_buy(b, c.uid, int(m[0]), "да" in [x.lower() for x in c.args[1:]])
    await c.reply(text, "shop")



# ── игроки: гардероб ──
async def render_wardrobe(b, uid, page):
    items = await b.db.q("SELECT c.* FROM pch_inventory i JOIN pch_clothes c ON c.id=i.item_id "
                         "WHERE i.user_id=? ORDER BY c.type,c.id", (uid,))
    worn = {r["type"]: r["item_id"] for r in await b.db.q("SELECT type,item_id FROM pch_worn WHERE user_id=?", (uid,))}
    byid = {i["id"]: i for i in items}
    out = ["👔 ГАРДЕРОБ", "━━━━━━━━━━━━━━", "Образ сейчас:"]
    for t in TYPE_ORDER:
        it = byid.get(worn.get(t))
        out.append(f"{CLOTH_TYPES[t][0]} {CLOTH_TYPES[t][1]}: {it['name'] if it else '—'}")
    sb, sid = await b.set_bonus(uid)
    if sid:
        row = await b.db.q1("SELECT name FROM pch_sets WHERE id=?", (sid,))
        out.append(f"🎒 Полный сет «{row['name'] if row else sid}» надет: +10% к доходу")
    out.append("━━━━━━━━━━━━━━")
    if not items:
        out.append("Пока пусто. Загляните в магазин: /магазин")
        return "\n".join(out), None
    pages = (len(items) + WARDROBE_PAGE - 1) // WARDROBE_PAGE
    page = min(max(page, 1), pages)
    chunk = items[(page - 1) * WARDROBE_PAGE: page * WARDROBE_PAGE]
    out.append(f"Ваша одежда ({len(items)}) · стр. {page}/{pages}:")
    for it in chunk:
        out.append(f"№{it['id']} {cname(it)}{' · 👈 надето' if worn.get(it['type']) == it['id'] else ''}")
    clothes, sets, mem = await shop_data(b)
    full = [st for s_id, st in sets.items() if mem.get(s_id) and all(i in byid for i in mem[s_id])]
    if full:
        out.append("━━━━━━━━━━━━━━\nСеты целиком: " + ", ".join(f"«{st['name']}» (№{st['id']})" for st in full[:10]))
    out.append("━━━━━━━━━━━━━━\nНадеть можно кнопкой или: /надеть N · /надеть сет N · /снять тип | N | все"
               + (f"\nДальше: /гардероб {page + 1}" if page < pages else ""))
    rows = []
    for k in range(0, len(chunk), 2):
        row_btns = []
        for it in chunk[k:k + 2]:
            label = f"{CLOTH_TYPES[it['type']][0]} {it['name']}"[:30]
            row_btns.append((label, {"cmd": "wear", "id": it["id"], "page": page},
                             "secondary" if worn.get(it["type"]) == it["id"] else "primary"))
        rows.append(row_btns)
    nav = []
    if page > 1:
        nav.append(("⬅️ Назад", {"cmd": "ward", "page": page - 1}, "secondary"))
    if page < pages:
        nav.append(("Вперёд ➡️", {"cmd": "ward", "page": page + 1}, "secondary"))
    if nav:
        rows.append(nav)
    return "\n".join(out), (ikb(rows) if rows else None)


@command("гардероб", "wardrobe")
async def h_wardrobe(b, c):
    page = int(c.args[0]) if c.args and c.args[0].isdigit() else 1
    text, kb = await render_wardrobe(b, c.uid, page)
    await c.reply(text, "wardrobe", ikb=kb)


async def do_wear_item(b, uid, item_id):
    row = await b.db.q1("SELECT * FROM pch_clothes WHERE id=?", (item_id,))
    if not row:
        return "❌ Такой вещи нет. Гардероб: /гардероб"
    owned = {r["item_id"] for r in await b.db.q("SELECT item_id FROM pch_inventory WHERE user_id=?", (uid,))}
    if item_id not in owned:
        return "❌ У вас нет этой вещи. Купить: /магазин"
    await b.db.x("INSERT OR REPLACE INTO pch_worn(user_id,type,item_id) VALUES(?,?,?)", (uid, row["type"], item_id))
    await b.quest_progress(uid, "wear")
    _, sid = await b.set_bonus(uid)
    extra = await b.grant_ach(uid, "set_full") if sid else ""
    note = "\n🎒 Полный сет надет: +10% к доходу" if sid else ""
    return f"👔 Надето: {cname(row)}\nОбраз: {await b.outfit_line(uid)}{note}{extra}"


@command("надеть", "wear")
async def h_wear(b, c):
    kind, row = await find_thing(b, c.raw) if c.raw.strip() else ("item", None)
    if not row:
        return await c.reply("Использование: /надеть <номер или название> · /надеть сет <номер>\nВаша одежда: /гардероб")
    items = await thing_items(b, kind, row)
    owned = {r["item_id"] for r in await b.db.q("SELECT item_id FROM pch_inventory WHERE user_id=?", (c.uid,))}
    if not items:
        return await c.reply("❌ В этом сете пока нет вещей.")
    miss = [i for i in items if i["id"] not in owned]
    if miss:
        return await c.reply("❌ У вас нет: " + ", ".join(cname(i) for i in miss) + "\nКупить: /магазин")
    for it in items:
        await b.db.x("INSERT OR REPLACE INTO pch_worn(user_id,type,item_id) VALUES(?,?,?)", (c.uid, it["type"], it["id"]))
    await b.quest_progress(c.uid, "wear")
    _, sid = await b.set_bonus(c.uid)
    extra = await b.grant_ach(c.uid, "set_full") if sid else ""
    note = "\n🎒 Полный сет надет: +10% к доходу" if sid else ""
    await c.reply(f"👔 Надето: {', '.join(cname(i) for i in items)}\nОбраз: {await b.outfit_line(c.uid)}{note}{extra}", "wardrobe")


@command("снять", "unwear", "раздеться")
async def h_unwear(b, c):
    q = clean(c.raw).lower()
    if q in ("все", "всё", "all"):
        await b.db.x("DELETE FROM pch_worn WHERE user_id=?", (c.uid,))
        return await c.reply("👔 Всё снято.")
    t = type_of(q)
    if t:
        n = await b.db.x("DELETE FROM pch_worn WHERE user_id=? AND type=?", (c.uid, t))
    elif q.lstrip("#№").isdigit():
        n = await b.db.x("DELETE FROM pch_worn WHERE user_id=? AND item_id=?", (c.uid, int(q.lstrip("#№"))))
    else:
        return await c.reply(f"Использование: /снять <тип | номер | все>\nТипы: {TYPES_HINT}")
    await c.reply("👔 Снято." if n else "Этого на вас не надето.")


@command("партнерка", "партнёрка", "реф", "ref", "referral")
async def h_ref(b, c):
    u = c.u
    code = u["ref_code"]
    for _ in range(5):
        if code:
            break
        try:
            code = "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=8))
            await b.db.x("UPDATE users SET ref_code=? WHERE id=?", (code, c.uid))
        except Exception:
            code = None
    if not code:
        return await c.reply("⚠️ Не удалось создать ссылку, попробуйте ещё раз.")
    paid2 = (await b.db.q1("SELECT COUNT(*) n FROM users WHERE ref_by=? AND ref_paid=1", (c.uid,)))["n"]
    earned = u["refs"] * REF_FIRST + paid2 * REF_SECOND
    await c.reply("\n".join([
        "🤝 ПАРТНЁРСКАЯ ПРОГРАММА", "━━━━━━━━━━━━━━", "🔗 Ваша ссылка:", f"https://vk.me/club{VK_ID}?ref={code}", "",
        f"Друг переходит по ссылке и нажимает «Начать» — вам обоим сразу по {fm(REF_FIRST)}.",
        f"Второй этап: ещё {fm(REF_SECOND)} каждому, когда друг дойдёт до 5 уровня (суммарно {fm(REF_REWARD)}).",
        "Награда только за новых игроков, которые ещё не писали боту.", "",
        f"👥 Приглашено: {u['refs']} (до 5 уровня дошли: {paid2})", f"💰 Заработано: {fm(earned)}"]), "partner")


# ═════════════════════════ Задания · достижения · история · напоминания · престиж · дуэли ═════════════════════════
async def quests_text(b, uid):
    rows = await b.ensure_quests(uid)
    lines = [f"📋 ЗАДАНИЯ · {today_str()}", "━━━━━━━━━━━━━━"]
    ready = False
    for r in rows:
        q = QUEST_BY_ID.get(r["quest_id"])
        if not q:
            continue
        done = r["progress"] >= r["need"]
        mark = "✅" if r["claimed"] else ("🎁" if done else "⬜")
        if done and not r["claimed"]:
            ready = True
        lines.append(f"{mark} {q[2]} — {r['progress']}/{r['need']} · +{fm(q[4])}")
    lines.append("━━━━━━━━━━━━━━")
    lines.append("📩 Забрать награду: /задания забрать" if ready else "Выполняйте задания в течение дня — прогресс считается сам.")
    return "\n".join(lines), ready


@command("задания", "квесты", "quests")
async def h_quests(b, c):
    if c.args and c.args[0].lower() in ("забрать", "claim"):
        total, cnt = await b.claim_quests(c.uid)
        if not cnt:
            return await c.reply("Пока нет выполненных заданий к выдаче. Список: /задания")
        return await c.reply(f"🎁 Награда за задания: +{fm(total)} ({cnt} шт.)\n💰 Баланс: {fm(await b.balance(c.uid))}", "bonus")
    text, ready = await quests_text(b, c.uid)
    kb = ikb([[("🎁 Забрать награду", {"cmd": "act", "act": "quests_claim"}, "positive")]]) if ready else None
    await c.reply(text, "bonus", ikb=kb)


async def achs_text(b, uid, xp):
    owned = {r["ach_id"] for r in await b.db.q("SELECT ach_id FROM pch_ach WHERE user_id=?", (uid,))}
    lines = [f"🏆 ДОСТИЖЕНИЯ · {len(owned)}/{len(ACHIEVEMENTS)}", "━━━━━━━━━━━━━━"]
    for aid, (title, desc, reward) in ACHIEVEMENTS.items():
        lines.append(f"{'✅' if aid in owned else '⬜'} {title} — {desc} · +{fm(reward)}")
    lv = lvl_of(xp)
    lines += ["━━━━━━━━━━━━━━", "🔓 Открывается по уровням:"]
    for l, w in LEVEL_UNLOCKS:
        lines.append(f"{'✅' if lv >= l else '⬜'} {l} уровень — {w}")
    return "\n".join(lines)


@command("достижения", "ачивки", "achievements")
async def h_achs(b, c):
    await c.reply(await achs_text(b, c.uid, c.u["xp"]))



REASON_TITLES = {"bonus": "бонус", "work": "работа", "biz_collect": "сбор бизнеса", "casino_bet": "казино: ставка",
                 "casino_win": "казино: выигрыш", "slots_bet": "слоты: ставка", "slots_win": "слоты: выигрыш",
                 "transfer_out": "перевод", "transfer_in": "перевод получен", "reward_like": "лайк под постом",
                 "reward_comment": "комментарий под постом", "unreward_like": "лайк убран", "quests": "задания",
                 "ref_stage1": "партнёрка: этап 1", "ref_stage2": "партнёрка: этап 2", "clan_donate": "взнос в клан",
                 "clan_battle_win": "битва кланов", "duel_win": "выигрыш дуэли", "duel_refund": "возврат дуэли",
                 "admin_give": "выдача админа", "admin_take": "списание админом", "vip_buy": "покупка VIP",
                 "tax": "налог государства", "fine": "штраф полиции"}


@command("история", "history")
async def h_history(b, c):
    n = int(c.args[0]) if c.args and c.args[0].isdigit() else 15
    n = min(max(n, 1), 30)
    rows = await b.db.q("SELECT * FROM pch_ledger WHERE user_id=? ORDER BY id DESC LIMIT ?", (c.uid, n))
    if not rows:
        return await c.reply("🧾 История пуста. Операции (бонусы, ставки, покупки) появятся здесь после первых действий.")
    lines = ["🧾 ИСТОРИЯ ОПЕРАЦИЙ", "━━━━━━━━━━━━━━"]
    for r in rows:
        reason = REASON_TITLES.get(r["reason"], r["reason"])
        if r["reason"].startswith(("biz_buy", "biz_up", "biz_sell", "house_buy", "car_buy", "house_sell", "car_sell", "shop_buy", "ach:")):
            reason = {"biz_buy": "покупка бизнеса", "biz_up": "улучшение бизнеса", "biz_sell": "продажа бизнеса",
                      "house_buy": "покупка дома", "car_buy": "покупка машины", "house_sell": "продажа дома",
                      "car_sell": "продажа машины", "shop_buy": "магазин одежды"}.get(r["reason"].split(":")[0], "достижение")
        sign = "+" if r["delta"] >= 0 else "−"
        lines.append(f"{sign}{fm(abs(r['delta']))} · {reason} · {dt(r['ts'])[:10]}")
    await c.reply("\n".join(lines))


@command("напоминания", "уведомления", "notify")
async def h_notify(b, c):
    a = c.args[0].lower() if c.args else ""
    if a in ("вкл", "on", "1", "да", "enable"):
        val = 1
    elif a in ("выкл", "off", "0", "нет", "disable"):
        val = 0
    else:
        val = 0 if c.u.get("notify") else 1
    await b.db.x("UPDATE users SET notify=? WHERE id=?", (val, c.uid))
    if val:
        await c.reply("🔔 Напоминания включены: напишу в личку, когда будет готов бонус или накопится "
                      "выручка бизнеса (от часа). Отключить: /напоминания выкл")
    else:
        await c.reply("🔕 Напоминания выключены. Включить: /напоминания вкл")


@command("престиж", "prestige")
async def h_prestige(b, c):
    u = c.u
    prestige = u.get("prestige", 0)
    if lvl_of(u["xp"]) < PRESTIGE_MIN_LVL:
        return await c.reply(f"⭐ Престиж открывается с {PRESTIGE_MIN_LVL} уровня. У вас: {lvl_of(u['xp'])}.")
    cost = 2_000_000 * (prestige + 1) ** 2  # повторные звёзды дорожают квадратично — это главный сток мёда эндгейма
    if not await b.spend(c.uid, cost):
        return await c.reply(f"⭐ Следующая звезда стоит {fm(cost)}, у вас {fm(u['money'])} Каждая звезда: +10% ко всему доходу навсегда, прогресс не сбрасывается.")
    await b.record_spend(c.uid, cost, "prestige_buy")
    await b.db.x("UPDATE users SET prestige=prestige+1 WHERE id=?", (c.uid,))
    extra = await b.grant_ach(c.uid, "prestige1") + await b.check_achs(await b.user(c.uid))
    await c.reply(f"⭐ Престиж: {prestige + 1} звёзд! Теперь +{(prestige + 1) * 10}% ко всему доходу "
                  f"(списано {fm(cost)}). Следующая звезда: {fm(2_000_000 * (prestige + 2) ** 2)}.{extra}", "vip")


DUEL_TTL = 300  # секунд на принятие вызова


async def expire_duels(b, uid=None):
    """Возвращает ставки по истёкшим открытым дуэлям."""
    q = "SELECT * FROM pch_duels WHERE status='open' AND ts<?"
    args = [now() - DUEL_TTL]
    if uid:
        q += " AND (challenger=? OR opponent=?)"
        args += [uid, uid]
    for d in await b.db.q(q, args):
        if await b.db.x("UPDATE pch_duels SET status='expired' WHERE id=? AND status='open'", (d["id"],)):
            await b.give_money(d["challenger"], d["stake"], "duel_refund")
            await b.send(d["challenger"], f"⌛ Дуэль №{d['id']} истекла без ответа — ставка {fm(d['stake'])} возвращена.", "battle")


async def duel_accept(b, did, uid):
    d = await b.db.q1("SELECT * FROM pch_duels WHERE id=?", (did,))
    if not d:
        return "❌ Дуэль не найдена."
    if d["opponent"] != uid:
        return "❌ Этот вызов адресован другому игроку."
    if d["status"] != "open":
        return "❌ Эта дуэль уже завершена."
    if now() - d["ts"] > DUEL_TTL:
        await expire_duels(b)
        return "⌛ Дуэль истекла, ставка соперника возвращена."
    opp = await b.user(uid)
    if opp["ban_until"] > now():
        return "❌ Вы в бане и не можете участвовать в дуэлях."
    if not await b.spend(uid, d["stake"]):
        if await b.db.x("UPDATE pch_duels SET status='cancelled' WHERE id=? AND status='open'", (did,)):
            await b.give_money(d["challenger"], d["stake"], "duel_refund")
            await b.send(d["challenger"], f"⚔️ Дуэль №{did} отменена: у соперника не хватило мёда. Ставка {fm(d['stake'])} возвращена.", "battle")
        return f"❌ Не хватает мёда: нужно {fm(d['stake'])}."
    await b.record_spend(uid, d["stake"], "duel_stake")
    chal = await b.user(d["challenger"])
    pc = power(chal, await b.assets(chal["id"])) * random.uniform(0.85, 1.15)
    po = power(opp, await b.assets(uid)) * random.uniform(0.85, 1.15) * 1.05  # у принимающего бонус защитника
    winner, loser = (chal, opp) if pc > po else (opp, chal)
    payout = int(d["stake"] * 2 * 0.95)  # комиссия 5% с банка уходит в никуда (сток для экономики)
    await b.db.x("UPDATE pch_duels SET status='done',winner=? WHERE id=?", (winner["id"], did))
    await b.db.x("UPDATE users SET last_duel=? WHERE id IN (?,?)", (now(), chal["id"], uid))
    await b.give_money(winner["id"], payout, "duel_win")
    await b.db.x("UPDATE users SET xp=xp+25 WHERE id=?", (winner["id"],))
    await b.db.x("UPDATE users SET xp=xp+5 WHERE id=?", (loser["id"],))
    await b.quest_progress(chal["id"], "duel")
    await b.quest_progress(uid, "duel")
    await b.quest_progress(winner["id"], "duel_win")
    extra = await b.grant_ach(winner["id"], "duel_win") + await b.check_achs(await b.user(winner["id"]))
    text = (f"⚔️ ДУЭЛЬ №{did} · ставка {fm(d['stake'])}\n🏆 Победил {ln(winner)}: +{fm(payout)} и +25 xp"
            f"\n🎲 Мощь: {int(pc)} : {int(po)} (у принимающего бонус защитника +5%){extra}")
    await b.send(chal["id"], text, "battle")
    return text


async def duel_decline(b, did, uid):
    d = await b.db.q1("SELECT * FROM pch_duels WHERE id=?", (did,))
    if not d or d["opponent"] != uid:
        return "❌ Этот вызов не для вас."
    if d["status"] != "open":
        return "❌ Эта дуэль уже завершена."
    if now() - d["ts"] > DUEL_TTL:
        await expire_duels(b)
        return "⌛ Дуэль уже истекла, ставка соперника возвращена."
    if await b.db.x("UPDATE pch_duels SET status='declined' WHERE id=? AND status='open'", (did,)):
        await b.give_money(d["challenger"], d["stake"], "duel_refund")
        await b.send(d["challenger"], f"⚔️ Вызов №{did} отклонён. Ставка {fm(d['stake'])} возвращена.", "battle")
    return "❌ Дуэль отклонена, ставка соперника возвращена."


@command("дуэль", "duel")
async def h_duel(b, c):
    await expire_duels(b, c.uid)
    sub = c.args[0].lower() if c.args else ""
    if sub in ("принять", "accept", "да"):
        d = await b.db.q1("SELECT * FROM pch_duels WHERE opponent=? AND status='open' ORDER BY id DESC", (c.uid,))
        if not d:
            return await c.reply("У вас нет открытых вызовов на дуэль.")
        return await c.reply(await duel_accept(b, d["id"], c.uid), "battle")
    if sub in ("отклонить", "decline", "нет"):
        d = await b.db.q1("SELECT * FROM pch_duels WHERE opponent=? AND status='open' ORDER BY id DESC", (c.uid,))
        if not d:
            return await c.reply("У вас нет открытых вызовов на дуэль.")
        return await c.reply(await duel_decline(b, d["id"], c.uid), "battle")
    tid, rest = await b.target(c)
    stake = None
    for tok in rest.split():
        stake = parse_amount(tok, c.u["money"])
        if stake:
            break
    if not tid or tid <= 0 or tid == c.uid or not stake:
        return await c.reply(f"⚔️ Использование: /дуэль @user <ставка от 100🍯>\nВызов уходит сопернику в личку, "
                             f"доступен с {DUEL_MIN_LVL} уровня, комиссия с банка 5%.")
    if lvl_of(c.u["xp"]) < DUEL_MIN_LVL:
        return await c.reply(f"⚔️ Дуэли доступны с {DUEL_MIN_LVL} уровня. У вас: {lvl_of(c.u['xp'])}.")
    if stake < 100 or stake > 1_000_000:
        return await c.reply("⚔️ Ставка: от 100🍯 до 1 000 000🍯.")
    opp = await b.user(tid)
    if opp["ban_until"] > now():
        return await c.reply("❌ Этот игрок в бане и не может участвовать в дуэлях.")
    left = (c.u.get("last_duel") or 0) + 600 - now()
    if left > 0:
        return await c.reply(f"⏳ Передышка между дуэлями: {fdur(left)}.")
    if await b.db.q1("SELECT 1 AS x FROM pch_duels WHERE status='open' AND "
                     "((challenger=? AND opponent=?) OR (challenger=? AND opponent=?))",
                     (c.uid, tid, tid, c.uid)):
        return await c.reply("⚔️ Между вами уже есть открытый вызов — дождитесь ответа или истечения (5 мин).")
    if not await b.spend(c.uid, stake):
        return await c.reply(f"❌ Не хватает мёда. Ваш баланс: {fm(c.u['money'])}")
    await b.record_spend(c.uid, stake, "duel_stake")
    did = (await b.db.run("INSERT INTO pch_duels(challenger,opponent,stake,ts) VALUES(?,?,?,?)",
                          (c.uid, tid, stake, now()))).last
    await b.db.x("UPDATE users SET last_duel=? WHERE id=?", (now(), c.uid))
    await b.quest_progress(c.uid, "duel")
    kb = ikb([[("⚔️ Принять", {"cmd": "duel", "id": did, "ok": 1}, "positive"),
               ("❌ Отклонить", {"cmd": "duel", "id": did}, "negative")]])
    await b.send(tid, f"⚔️ Вызов на дуэль от {ln(c.u)}!\n💰 Ставка: {fm(stake)} · у вас {fm(opp['money'])}\n"
                      f"Мощь зависит от уровня, машин и домов. Вызов сгорит через 5 минут.", "battle", ikb=kb)
    await c.reply(f"⚔️ Вызов №{did} отправлен {ln(opp)}. Ставка {fm(stake)} зарезервирована: "
                  f"вернётся при отказе или истечении за 5 минут.")


# ═════════════════════════ Дурак (комнаты 2–4 игрока, 36 карт, не переводной) ═════════════════════════
# Карты лежат в личках игроков; стол и каждый ход — публичным сообщением с новым фото в чат комнаты.
DURAK_TURN_SECONDS = 180  # 3 минуты на ход
DURAK_RANKS = ["6", "7", "8", "9", "10", "J", "Q", "K", "A"]
DURAK_SUITS = ["♠", "♥", "♦", "♣"]  # индексы 0..3; козырь определяется по нижней карте колоды
FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = None
_FONT_CACHE = {}


def _pil_font(size, bold=False):
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    names = ["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf"]
    font = None
    for base in (FONTS_DIR, "/usr/share/fonts/truetype/dejavu"):
        for name in names:
            try:
                font = ImageFont.truetype(os.path.join(base, name), size)
                break
            except Exception:
                continue
        if font is not None:
            break
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def d_rank(code):
    return 6 + code % 9


def d_suit(code):
    return code // 9


def d_label(code):
    return f"{DURAK_RANKS[code % 9]}{DURAK_SUITS[code // 9]}"


def d_beats(att, dfn, trump):
    return (d_suit(dfn) == d_suit(att) and d_rank(dfn) > d_rank(att)) or (d_suit(dfn) == trump and d_suit(att) != trump)


def _d_hand(state, uid):
    return state["hands"].setdefault(str(uid), [])


def _d_sorted(hand):
    return sorted(hand, key=lambda c: (d_suit(c), d_rank(c)))


def _d_seat_next(players, uid):
    return players[(players.index(uid) + 1) % len(players)]


def _d_rotation(players, start):
    i = players.index(start)
    return [players[(i + k) % len(players)] for k in range(len(players))]


def _d_next_active(state, uid):
    cand = _d_seat_next(state["players"], uid)
    while cand in state["out"]:
        cand = _d_seat_next(state["players"], cand)
    return cand


def _d_throw_order(state):
    return [u for u in _d_rotation(state["players"], state["attacker"])
            if u != state["defender"] and u not in state["out"]]


def _d_refill(state, last_uid=None):
    order = _d_rotation(state["players"], state["attacker"])
    if last_uid is not None and last_uid in order:
        order = [u for u in order if u != last_uid] + [last_uid]
    for uid in order:
        hand = _d_hand(state, uid)
        while len(hand) < 6 and state["deck"]:
            hand.append(state["deck"].pop(0))
    for uid in state["players"]:
        state["hands"][str(uid)] = _d_sorted(_d_hand(state, uid))


def _d_finish_bout(state, success, events, names):
    defender = state["defender"]
    flat = []
    for pair in state["table"]:
        flat.append(pair["a"])
        if pair["d"] is not None:
            flat.append(pair["d"])
    state["table"] = []
    if success:
        events.append(f"✅ {names[defender]} отбился!")
    else:
        _d_hand(state, defender).extend(flat)
        state["hands"][str(defender)] = _d_sorted(_d_hand(state, defender))
        events.append(f"🃏 {names[defender]} забирает карты со стола")
    _d_refill(state, last_uid=None if success else defender)
    if not state["deck"]:
        for uid in _d_rotation(state["players"], state["attacker"]):
            if not _d_hand(state, uid) and uid not in state["out"]:
                state["out"].append(uid)
    active = [u for u in state["players"] if u not in state["out"]]
    if len(active) <= 1:
        loser = active[0] if active else 0
        state["winners"] = [u for u in state["players"] if u != loser]
        state["loser"] = loser
        state["ended"] = True
        state["phase"] = "done"
        state["turn"] = 0
        state["queue"] = []
        events.append(f"🏁 Партия окончена! Дурак: {names[loser]}." if loser else "🏁 Ничья! Все вышедшие делят банк.")
        return
    cand = defender if success else _d_next_active(state, defender)
    while cand in state["out"]:
        cand = _d_seat_next(state["players"], cand)
    state["attacker"] = cand
    state["defender"] = _d_next_active(state, cand)
    state["phase"] = "attack"
    state["turn"] = cand
    state["queue"] = []
    state["limit"] = len(_d_hand(state, state["defender"]))


def _d_pass(state, events, names):
    if not state["queue"]:
        raise ValueError("Сейчас некому пасовать.")
    uid = state["queue"].pop(0)
    events.append(f"⏭ {names[uid]} пасует")
    if state["queue"]:
        state["turn"] = state["queue"][0]
    else:
        _d_finish_bout(state, True, events, names)


def _d_timeout_step(state, events, names):
    if state["phase"] == "attack":
        old = state["attacker"]
        new_att = _d_next_active(state, state["defender"])
        state["attacker"] = new_att
        state["defender"] = _d_next_active(state, new_att)
        state["limit"] = len(_d_hand(state, state["defender"]))
        state["turn"] = new_att
        state["queue"] = []
        events.append(f"⏳ {names[old]} не успел начать бой за 3 минуты — атака переходит {names[new_att]}")
    elif state["phase"] == "defense":
        events.append(f"⏳ {names[state['defender']]} не успел отбиться за 3 минуты")
        _d_finish_bout(state, False, events, names)
    elif state["phase"] == "throw":
        _d_pass(state, events, names)


def _d_process_timeouts(state, turn_until, names, events):
    steps = 0
    while turn_until and turn_until < now() and not state.get("ended") and steps < 50:
        _d_timeout_step(state, events, names)
        turn_until += DURAK_TURN_SECONDS
        steps += 1
    if state.get("ended"):
        return 0
    return turn_until if turn_until and turn_until > now() else now() + DURAK_TURN_SECONDS


def _d_apply(state, uid, action, card, target, events, names):
    if state.get("ended"):
        raise ValueError("Партия уже окончена.")
    if uid not in state["players"]:
        raise ValueError("Вы не участник этой комнаты.")
    if state["turn"] != uid:
        raise ValueError(f"Сейчас ход {names.get(state['turn'], 'другого игрока')}, а не ваш.")
    hand = _d_hand(state, uid)
    phase = state["phase"]
    if action == "take":
        if phase != "defense":
            raise ValueError("Взять можно только когда вы отбиваетесь.")
        events.append(f"🃏 {names[uid]} берёт карты")
        _d_finish_bout(state, False, events, names)
        return
    if action == "pass":
        if phase != "throw":
            raise ValueError("Пасовать можно только в фазе подкидывания.")
        _d_pass(state, events, names)
        return
    if action != "play":
        raise ValueError("Неизвестное действие. Доступно: сходить, бить, взять, пас.")
    if card is None or card not in hand:
        raise ValueError("У вас нет такой карты. Номера карт — в вашем последнем сообщении из лички.")
    if phase == "attack":
        hand.remove(card)
        state["table"].append({"a": card, "d": None})
        state["phase"] = "defense"
        state["turn"] = state["defender"]
        events.append(f"⚔️ {names[uid]} ходит {d_label(card)}")
    elif phase == "throw":
        ranks = {d_rank(p["a"]) for p in state["table"]} | {d_rank(p["d"]) for p in state["table"] if p["d"] is not None}
        if d_rank(card) not in ranks:
            raise ValueError("Подкидывать можно только карты рангов, уже лежащих на столе.")
        if len(state["table"]) >= state.get("limit", 6):
            raise ValueError("Больше подкидывать нельзя: у защитника столько карт, сколько пар на столе.")
        hand.remove(card)
        state["table"].append({"a": card, "d": None})
        state["phase"] = "defense"
        state["turn"] = state["defender"]
        state["queue"] = []
        events.append(f"⚔️ {names[uid]} подкидывает {d_label(card)}")
    elif phase == "defense":
        idx = None
        if target is not None:
            if not (1 <= target <= len(state["table"])):
                raise ValueError("Такой пары на столе нет.")
            idx = target - 1
            if state["table"][idx]["d"] is not None:
                raise ValueError("Эта пара уже побита.")
            if not d_beats(state["table"][idx]["a"], card, state["trump"]):
                raise ValueError(f"{d_label(card)} не бьёт {d_label(state['table'][idx]['a'])}.")
        else:
            for i, pair in enumerate(state["table"]):
                if pair["d"] is None and d_beats(pair["a"], card, state["trump"]):
                    idx = i
                    break
            if idx is None:
                raise ValueError("Этой картой ничего нельзя побить. Остаётся «взять».")
        hand.remove(card)
        state["table"][idx]["d"] = card
        events.append(f"🛡 {names[uid]} бьёт {d_label(state['table'][idx]['a'])} картой {d_label(card)}")
        if all(p["d"] is not None for p in state["table"]):
            state["queue"] = _d_throw_order(state)
            if state["queue"]:
                state["phase"] = "throw"
                state["turn"] = state["queue"][0]
            else:
                _d_finish_bout(state, True, events, names)
        # иначе фаза остаётся defense:true и тот же игрок бьёт следующую карту
    else:
        raise ValueError("Сейчас нельзя ходить картой.")
    state["hands"][str(uid)] = _d_sorted(_d_hand(state, uid))


def _d_parse_selector(state, uid, token):
    """Номер карты из руки (по сортировке из лички) или запись вида 10♥ / Qs. None — не разобрали."""
    hand = _d_sorted(_d_hand(state, uid)) if state else []
    token = (token or "").strip()
    if token.isdigit():
        i = int(token) - 1
        return hand[i] if 0 <= i < len(hand) else None
    m = re.fullmatch(r"(10|[6-9]|[jqkaJQKA])\s*([♠♥♦♣shdcSHDC])", token)
    if not m:
        return None
    rv = m.group(1).upper()
    rank = int(rv) if rv.isdigit() else {"J": 11, "Q": 12, "K": 13, "A": 14}[rv]
    suit = {"♠": 0, "S": 0, "♥": 1, "H": 1, "♦": 2, "D": 2, "♣": 3, "C": 3}[m.group(2).upper()]
    return suit * 9 + (rank - 6)


# ── картинки через Pillow: стол и рука, каждый ход — новый снимок ──
def _draw_card(draw, x, y, code, w=92, h=128, gold=False, num=None, back=False):
    if back:
        draw.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=(28, 66, 150), outline=(240, 240, 240), width=2)
        draw.rounded_rectangle([x + 8, y + 8, x + w - 8, y + h - 8], radius=7, outline=(180, 200, 255), width=2)
        draw.text((x + w // 2 - 10, y + h // 2 - 16), "?", font=_pil_font(30, True), fill=(220, 230, 255))
        return
    suit, rank = d_suit(code), d_rank(code)
    color = (200, 30, 45) if suit in (1, 2) else (25, 25, 35)
    draw.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=(252, 252, 250),
                           outline=(230, 180, 40) if gold else (40, 40, 40), width=4 if gold else 2)
    label = f"{DURAK_RANKS[rank - 6]}{DURAK_SUITS[suit]}"
    draw.text((x + 7, y + 5), label, font=_pil_font(25, True), fill=color)
    draw.text((x + w // 2 - 17, y + h // 2 - 26), DURAK_SUITS[suit], font=_pil_font(44, True), fill=color)
    if num is not None:
        cx, cy = x + w // 2, y + h + 4
        draw.ellipse([cx - 15, cy, cx + 15, cy + 30], fill=(20, 20, 30), outline=(255, 255, 255), width=2)
        txt = str(num)
        bb = draw.textbbox((0, 0), txt, font=_pil_font(17, True))
        draw.text((cx - (bb[2] - bb[0]) // 2, cy + 5), txt, font=_pil_font(17, True), fill=(255, 255, 255))


def _center_text(draw, cx, y, text, size, fill, bold=True):
    font = _pil_font(size, bold)
    bb = draw.textbbox((0, 0), text, font=font)
    draw.text((cx - (bb[2] - bb[0]) // 2, y), text, font=font, fill=fill)


def durak_table_image(room, state, names):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1100, 650), (34, 96, 52))
        draw = ImageDraw.Draw(img)
        draw.text((24, 16), f"ДУРАК · комната #{room['id']}", font=_pil_font(32, True), fill=(255, 255, 255))
        draw.text((830, 22), f"ставка {room['stake']:,}".replace(",", " "), font=_pil_font(24, True), fill=(255, 230, 150))
        players = state["players"]
        bw = (1052 - 10 * (len(players) - 1)) // max(1, len(players))
        for i, uid in enumerate(players):
            x = 24 + i * (bw + 10)
            role = "ВЫШЕЛ" if uid in state["out"] else ("атака" if uid == state["attacker"] else ("защита" if uid == state["defender"] else ""))
            draw.rounded_rectangle([x, 66, x + bw, 126], radius=10, fill=(24, 72, 38), outline=(255, 255, 255), width=2)
            nm = (names.get(uid, f"id{uid}") or "")[:20]
            draw.text((x + 10, 74), nm, font=_pil_font(19, True), fill=(255, 255, 255))
            sub = f"карт: {len(_d_hand(state, uid))}" + (f" · {role}" if role else "")
            draw.text((x + 10, 100), sub, font=_pil_font(17), fill=(210, 240, 210))
        pairs = state["table"]
        if pairs:
            step = 150 if len(pairs) <= 5 else max(105, 980 // len(pairs))
            total_w = step * (len(pairs) - 1) + 92 + 24
            x0 = max(20, (1100 - total_w) // 2)
            for i, pair in enumerate(pairs):
                x = x0 + i * step
                draw.text((x + 34, 150), f"№{i + 1}", font=_pil_font(19, True), fill=(255, 255, 255))
                # Атакующая карта — НИЖНЯЯ (фон, ближе к атакующему), отбивающая кладётся
                # ПОВЕРХ неё сверху-сбоку. Раньше было наоборот: атака оказывалась на
                # месте отбивающей. Буквы А/З на картах — чтобы не путаться.
                ax, ay = x, 208
                dx, dy = x + 24, 176
                _draw_card(draw, ax, ay, pair["a"])
                if pair["d"] is not None:
                    _draw_card(draw, dx, dy, pair["d"], gold=(d_suit(pair["d"]) == state["trump"]))
                else:
                    draw.rounded_rectangle([dx, dy, dx + 92, dy + 128], radius=10, outline=(255, 255, 255), width=2)
                for bx, by, badge, fill in ((ax + 72, ay + 112, "АТ", (30, 100, 200)),
                                            (dx + 72, dy + 112, "ЗА", (200, 60, 40))):
                    draw.rounded_rectangle([bx - 17, by - 11, bx + 17, by + 11], radius=6,
                                           fill=fill, outline=(255, 255, 255), width=2)
                    bb = draw.textbbox((0, 0), badge, font=_pil_font(15, True))
                    draw.text((bx - (bb[2] - bb[0]) // 2, by - 9), badge, font=_pil_font(15, True), fill=(255, 255, 255))
        else:
            _center_text(draw, 550, 270, "Стол пуст — ждём первого хода", 30, (230, 255, 230))
        _draw_card(draw, 30, 452, state["trump_card"], gold=True)
        draw.text((30, 592), f"КОЗЫРЬ {DURAK_SUITS[state['trump']]}", font=_pil_font(22, True), fill=(255, 230, 150))
        deck_n = max(0, len(state["deck"]) - 1)
        for k in range(min(3, deck_n)):
            _draw_card(draw, 950 - k * 10, 470 + k * 3, 0, w=70, h=100, back=True)
        draw.text((800, 592), f"В колоде: {deck_n}", font=_pil_font(22, True), fill=(255, 255, 255))
        turn_txt = "Партия окончена" if state.get("ended") else f"Ход: {names.get(state['turn'], '')}"
        _center_text(draw, 550, 596, turn_txt, 24, (255, 255, 255))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=82)
        return buf.getvalue()
    except Exception as e:
        log.warning("фото стола дурака: %s", e)
        return None


def durak_hand_image(room, state, uid, name):
    if Image is None:
        return None
    try:
        from io import BytesIO
        img = Image.new("RGB", (1000, 540), (42, 54, 104))
        draw = ImageDraw.Draw(img)
        draw.text((24, 18), f"{(name or 'Игрок')[:24]} · комната #{room['id']}", font=_pil_font(29, True), fill=(255, 255, 255))
        draw.text((24, 58), f"Козырь: {DURAK_SUITS[state['trump']]} · золотым — козырные карты", font=_pil_font(21), fill=(200, 215, 255))
        hand = _d_sorted(_d_hand(state, uid))
        if not hand:
            _center_text(draw, 500, 250, "Рука пуста", 34, (255, 255, 255))
        else:
            w, h = 116, 160
            step = 140 if len(hand) == 1 else min(140, (956 - w) // (len(hand) - 1))
            x0 = (1000 - (w + step * (len(hand) - 1))) // 2
            for i, code in enumerate(hand):
                _draw_card(draw, x0 + i * step, 150, code, w=w, h=h, gold=(d_suit(code) == state["trump"]), num=i + 1)
        _center_text(draw, 500, 470, "Номер под картой — для команды /дурак сходить <номер>", 22, (220, 230, 255))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=82)
        return buf.getvalue()
    except Exception as e:
        log.warning("фото руки дурака: %s", e)
        return None


# ── БД: комнаты, игроки, состояние игры ──
async def _durak_my_room(b, uid):
    return await b.db.q1("SELECT r.* FROM pch_durak_rooms r JOIN pch_durak_players p ON p.room_id=r.id "
                         "WHERE p.user_id=? AND r.status IN ('waiting','playing') ORDER BY r.id DESC", (uid,))


async def _durak_players(b, rid):
    return [r["user_id"] for r in await b.db.q("SELECT user_id FROM pch_durak_players WHERE room_id=? ORDER BY seat", (rid,))]


async def _durak_names(b, uids):
    names, ln_s = {}, {}
    for uid in uids:
        u = await b.user(uid)
        names[uid] = u["name"] or f"id{uid}"
        ln_s[uid] = ln(u)
    return names, ln_s


async def _durak_save(b, rid, state, turn_until):
    await b.db.x("INSERT OR REPLACE INTO pch_durak_games(room_id,state,turn_until,updated) VALUES(?,?,?,?)",
                 (rid, json.dumps(state, ensure_ascii=False), int(turn_until or 0), now()))
    await b.db.x("UPDATE pch_durak_rooms SET updated=? WHERE id=?", (now(), rid))


async def durak_room_text(b, room):
    players = await _durak_players(b, room["id"])
    names, ln_s = await _durak_names(b, players or [room["creator"]])
    status_txt = {"waiting": "⏳ ожидает игроков", "playing": "🃏 идёт игра",
                  "done": "✅ завершена", "cancelled": "❌ отменена"}.get(room["status"], room["status"])
    lines = [f"🃏 ДУРАК · комната #{room['id']} «{room['title'] or 'Без названия'}» — {status_txt}",
             "━━━━━━━━━━━━━━",
             f"👑 Создатель: {ln_s.get(room['creator'], 'id' + str(room['creator']))}",
             f"💰 Ставка: {fm(room['stake'])} (минимум 100, максимума нет) · 👥 Игроки: {len(players)}/{room['max_players']}"
             + (" · 🔒 есть пароль" if room["password"] else " · без пароля")]
    g = await b.db.q1("SELECT * FROM pch_durak_games WHERE room_id=?", (room["id"],)) if room["status"] == "playing" else None
    state = None
    if g:
        state = json.loads(g["state"])
        lines += [f"♠️ Козырь: {DURAK_SUITS[state['trump']]} · в колоде: {len(state['deck'])}",
                  f"⚔️ Атака: {ln_s.get(state['attacker'], '')} · 🛡 Защита: {ln_s.get(state['defender'], '')}",
                  f"🎲 Ход: {ln_s.get(state['turn'], '—')} · ⏱ осталось {fdur(g['turn_until'] - now())} из 3 минут"]
        for uid in players:
            lines.append(f"• {ln_s.get(uid, '')} — карт: {len(_d_hand(state, uid))}{' · вышел' if uid in state['out'] else ''}")
    else:
        for uid in players:
            lines.append(f"• {ln_s.get(uid, '')}{' 👑' if uid == room['creator'] else ''}")
    return "\n".join(lines), state


def durak_create_help():
    return ("🃏 СОЗДАТЬ КОМНАТУ ДУРАКА\n━━━━━━━━━━━━━━\n"
            "/дурак создать <ставка> [макс:2-4] [пароль:xxx] [название комнаты]\n"
            "Примеры:\n/дурак создать 5000\n/дурак создать 50000 макс:4 пароль:777 Битва за мёд\n"
            "Ставка спишется у вас при создании, у остальных — при входе. "
            "Минимум 100🍯, максимума нет. Комнату найдут в /дурак список.")


async def durak_lobby(b, uid, query=""):
    rows = await b.db.q("SELECT r.*, u.name cname, (SELECT COUNT(*) FROM pch_durak_players p WHERE p.room_id=r.id) n "
                        "FROM pch_durak_rooms r JOIN users u ON u.id=r.creator WHERE r.status='waiting' ORDER BY r.id DESC LIMIT 30")
    q = (query or "").strip().lower()
    shown = []
    for r in rows:
        if r["n"] >= r["max_players"]:
            continue
        if q and q not in (r["title"] or "").lower() and q not in (r["cname"] or "").lower() and q != str(r["creator"]) and q != str(r["id"]):
            continue
        shown.append(r)
    if not shown:
        text = ("🃏 ДУРАК · открытых комнат нет.\nСоздайте свою: /дурак создать <ставка>\n" + durak_create_help())
        kb = ikb([[("🃏 Создать комнату", {"cmd": "durak_act", "act": "create_hint"}, "positive")]])
        return text, kb
    lines = ["🃏 ДУРАК · открытые комнаты", "━━━━━━━━━━━━━━"]
    for r in shown[:10]:
        lines.append(f"№{r['id']} «{r['title'] or 'Без названия'}»{' 🔒' if r['password'] else ''} · {fm(r['stake'])} · "
                     f"👥 {r['n']}/{r['max_players']} · создал [id{r['creator']}|{r['cname'] or r['creator']}]")
    lines.append("━━━━━━━━━━━━━━\nВойти: кнопкой ниже или /дурак войти <№> [пароль:xxx]\n"
                 "Найти по слову: /дурак список <слово>")
    rows_kb = []
    for r in shown[:6]:
        rows_kb.append([(f"🃏 Войти №{r['id']}", {"cmd": "durak_act", "act": "join", "room": r["id"]}, "positive")])
    rows_kb.append([("🃏 Создать комнату", {"cmd": "durak_act", "act": "create_hint"}, "secondary"),
                    ("🔄 Обновить", {"cmd": "casino_menu", "act": "durak"}, "secondary")])
    return "\n".join(lines), ikb(rows_kb)


async def durak_create_room(b, creator, peer, stake, max_players, password, title):
    mine = await _durak_my_room(b, creator)
    if mine:
        return f"🃏 Вы уже в комнате №{mine['id']} ({mine['status']}). Сначала выйдите: /дурак выйти"
    if not await b.spend(creator, stake):
        return f"❌ Не хватает мёда: нужно {fm(stake)}, у вас {fm((await b.user(creator))['money'])}"
    try:
        rid = (await b.db.run("INSERT INTO pch_durak_rooms(creator,peer_id,title,stake,password,max_players,status,created,updated) "
                              "VALUES(?,?,?,?,?,?, 'waiting', ?, ?)",
                              (creator, peer, title, stake, password, max_players, now(), now()))).last
        await b.db.x("INSERT INTO pch_durak_players(room_id,user_id,seat,joined) VALUES(?,?,1,?)", (rid, creator, now()))
    except Exception:
        await b.give_money(creator, stake, "durak_create_refund")
        return "❌ Не удалось создать комнату, ставка возвращена."
    await b.record_spend(creator, stake, f"durak_create:{rid}")
    room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
    text, _ = await durak_room_text(b, room)
    return (text + "\n\nКогда все зайдут — вы (создатель) жмёте «Начать» или: /дурак начать\n"
            f"Искать комнату: /дурак список (номер №{rid})")


async def durak_join(b, rid, uid, password):
    async with b.durak_locks[rid]:
        room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
        if not room:
            return "❌ Комнаты с таким номером нет."
        if room["status"] != "waiting":
            return f"❌ Комната #{rid} уже не принимает игроков (статус: {room['status']})."
        players = await _durak_players(b, rid)
        if uid in players:
            text, _ = await durak_room_text(b, room)
            return text
        mine = await _durak_my_room(b, uid)
        if mine:
            return f"❌ Вы уже в комнате №{mine['id']}. Сначала выйдите: /дурак выйти"
        if len(players) >= room["max_players"]:
            return "❌ В комнате нет свободных мест."
        if room["password"] and password != room["password"]:
            return (f"❌ Комната #{rid} закрыта паролем. Вход: /дурак войти {rid} пароль:<пароль>")
        u = await b.user(uid)
        if u["ban_until"] > now():
            return "❌ Вы в бане и не можете играть."
        if not await b.spend(uid, room["stake"]):
            return f"❌ Не хватает мёда: ставка {fm(room['stake'])}, у вас {fm(u['money'])}"
        seat = len(players) + 1
        await b.db.x("INSERT INTO pch_durak_players(room_id,user_id,seat,joined) VALUES(?,?,?,?)", (rid, uid, seat, now()))
        await b.record_spend(uid, room["stake"], f"durak_join:{rid}")
        text, _ = await durak_room_text(b, await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,)))
    await b.send(room["peer_id"], f"🃏 {ln(await b.user(uid))} присоединился к комнате #{rid} · ставка {fm(room['stake'])}")
    return text + "\n\nЖдём старта от создателя. Свои карты и ходы бот пришлёт в личку."


async def _durak_cancel_locked(b, room, players):
    for uid in players:
        await b.give_money(uid, room["stake"], f"durak_refund:{room['id']}")
    await b.db.x("UPDATE pch_durak_rooms SET status='cancelled',updated=? WHERE id=?", (now(), room["id"]))


async def durak_leave(b, rid, uid):
    async with b.durak_locks[rid]:
        room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
        if not room:
            return "❌ Комнаты с таким номером нет."
        if room["status"] == "playing":
            return "❌ Во время начавшейся партии выйти нельзя — доиграйте или дождитесь таймаутов (по 3 минуты на ход)."
        if room["status"] != "waiting":
            return "❌ Комната уже завершена."
        players = await _durak_players(b, rid)
        if uid not in players:
            return "❌ Вы не в этой комнате."
        if uid == room["creator"]:
            await _durak_cancel_locked(b, room, players)
            refunds, msg = players, f"🚪 Создатель закрыл комнату #{rid} до старта. Ставки всем возвращены."
        else:
            await b.db.x("DELETE FROM pch_durak_players WHERE room_id=? AND user_id=?", (rid, uid))
            await b.give_money(uid, room["stake"], f"durak_refund:{rid}")
            refunds, msg = [uid], f"🚪 {ln(await b.user(uid))} покинул комнату #{rid}. Ставка возвращена."
    await b.send(room["peer_id"], msg)
    for ruid in refunds:
        if ruid != room["peer_id"]:
            await b.send(ruid, msg)
    return msg


async def durak_start_room(b, rid, uid):
    async with b.durak_locks[rid]:
        room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
        if not room:
            return "❌ Комнаты с таким номером нет."
        if room["creator"] != uid:
            return "❌ Игру может начать только создатель комнаты."
        if room["status"] != "waiting":
            return "❌ Игра уже не запускается (комната не в ожидании)."
        players = await _durak_players(b, rid)
        if len(players) < 2:
            return "❌ Нужно минимум 2 игрока. Поделитесь номером комнаты: /дурак список"
        deck = list(range(36))
        random.shuffle(deck)
        trump_card = deck[-1]
        hands = {}
        for p in players:
            hands[str(p)] = _d_sorted([deck.pop(0) for _ in range(6)])
        attacker = random.choice(players)
        defender = _d_seat_next(players, attacker)
        state = {"players": players, "hands": hands, "deck": deck, "trump": d_suit(trump_card), "trump_card": trump_card,
                 "attacker": attacker, "defender": defender, "turn": attacker, "phase": "attack",
                 "table": [], "queue": [], "out": [], "limit": len(hands[str(defender)]), "ended": False}
        await b.db.x("UPDATE pch_durak_rooms SET status='playing',updated=? WHERE id=?", (now(), rid))
        await _durak_save(b, rid, state, now() + DURAK_TURN_SECONDS)
        ach_extra = ""
        for p in players:
            await b.quest_progress(p, "casino")
            await b.quest_progress(p, "durak")
            got = await b.grant_ach(p, "durak_play")
            if p == uid:
                ach_extra = got
    names, ln_s = await _durak_names(b, players)
    event = (f"🃏 Партия началась! Козырь — {d_label(trump_card)} ({DURAK_SUITS[state['trump']]}). "
             f"⚔️ Атакует {ln_s[attacker]}, 🛡 отбивается {ln_s[defender]}. У каждого по 6 карт, на ход — 3 минуты.")
    await durak_announce(b, room, state, event, names, ln_s)
    return event + "\nКарты у каждого — в личке. Ходите кнопками там или командами из помощи: /дурак помощь" + ach_extra


def durak_hand_text(state, uid):
    hand = _d_sorted(_d_hand(state, uid))
    lines = [f"🃏 Ваши карты (козырь — {DURAK_SUITS[state['trump']]}):"]
    if not hand:
        lines.append("Рука пуста.")
    for i, code in enumerate(hand):
        lines.append(f"{i + 1}. {d_label(code)}{' ⭐ козырь' if d_suit(code) == state['trump'] else ''}")
    return "\n".join(lines)


def durak_table_text(state, ln_s):
    lines = [f"♠️ Козырь: {DURAK_SUITS[state['trump']]} · в колоде карт: {len(state['deck'])} (нижняя — козырная)"]
    if state["table"]:
        for i, pair in enumerate(state["table"]):
            lines.append(f"Пара {i + 1}: {d_label(pair['a'])} → {d_label(pair['d']) if pair['d'] is not None else '❓ не побита'}")
    else:
        lines.append("Стол пуст.")
    for uid in state["players"]:
        role = "вышел" if uid in state["out"] else ("⚔️ атака" if uid == state["attacker"] else ("🛡 защита" if uid == state["defender"] else ""))
        lines.append(f"• {ln_s.get(uid, '')} — карт: {len(_d_hand(state, uid))} {role}".rstrip())
    if not state.get("ended"):
        lines.append(f"🎲 Ход: {ln_s.get(state['turn'], '')} · осталось 3 минуты")
    return "\n".join(lines)


def durak_move_buttons(rid, state, uid):
    if state.get("ended") or state["turn"] != uid:
        return None
    hand = _d_sorted(_d_hand(state, uid))
    phase = state["phase"]
    if phase == "attack":
        playable = hand
    elif phase == "throw":
        ranks = {d_rank(p["a"]) for p in state["table"]} | {d_rank(p["d"]) for p in state["table"] if p["d"] is not None}
        playable = [] if len(state["table"]) >= state.get("limit", 6) else [c for c in hand if d_rank(c) in ranks]
    elif phase == "defense":
        playable = [c for c in hand if any(p["d"] is None and d_beats(p["a"], c, state["trump"]) for p in state["table"])]
    else:
        playable = []
    rows = []
    for i in range(0, len(playable), 3):
        rows.append([(d_label(c), {"cmd": "dm", "room": rid, "card": c}, "primary") for c in playable[i:i + 3]])
    if phase == "defense":
        rows.append([("🃏 Взять карты", {"cmd": "dm", "room": rid, "act": "take"}, "negative")])
    elif phase == "throw":
        rows.append([("⏭ Пас / отбой", {"cmd": "dm", "room": rid, "act": "pass"}, "secondary")])
    return ikb(rows) if rows else None


def durak_phase_hint(state, uid, ln_s):
    if state.get("ended"):
        return "Партия окончена."
    if state["turn"] != uid:
        return f"Сейчас ход {ln_s.get(state['turn'], '')}. Ваши карты — для ориентира, ходить кнопками/командами можно в свой ход."
    return {"attack": "Ваш ход ⚔️: ходите картой (кнопка или /дурак сходить <номер>).",
            "defense": "Ваш ход 🛡: бейте карту кнопкой, /дурак бить <номер> или /дурак бить <№пары> <номер>. Нечем бить — /дурак взять.",
            "throw": "Ваш ход: подкинуть можно ранги со стола (/дурак сходить <номер>) или пас — /дурак пас."}.get(state["phase"], "")


async def durak_announce(b, room, state, event, names, ln_s):
    public = f"🃏 ДУРАК · комната #{room['id']} «{room['title'] or ''}»\n{event}\n━━━━━━━━━━━━━━\n{durak_table_text(state, ln_s)}"
    table_img = durak_table_image(room, state, names)
    await b.send(room["peer_id"], public, img_data=table_img)
    for uid in state["players"]:
        if not state.get("ended") and state["turn"] == uid:
            u = await b.user(uid)
            txt = (f"🃏 Комната #{room['id']}: {event}\n{durak_phase_hint(state, uid, ln_s)}\n"
                   f"{durak_hand_text(state, uid)}")
            await b.send(uid, txt, img_data=durak_hand_image(room, state, uid, u["name"]), ikb=durak_move_buttons(room["id"], state, uid))
        elif uid == room["peer_id"]:
            continue  # комната создана в ЛС этого игрока: общий снимок стола он уже получил выше
        else:
            # Раньше тут уходил голый текст — поэтому в личке фото появлялось редко.
            # Теперь каждый игрок после КАЖДОГО хода получает свежий снимок стола,
            # а чей сейчас ход — свою руку с кнопками.
            short = f"🃏 Комната #{room['id']}: {event}\n" + ("Партия окончена — смотрите итоги выше." if state.get("ended")
                                                             else f"Ход: {ln_s.get(state['turn'], '')}.")
            await b.send(uid, short, img_data=table_img)


async def _durak_payout(b, room, state, ln_s):
    pot = room["stake"] * len(state["players"])
    winners = state.get("winners") or []
    fee = int(pot * 0.05)
    share = (pot - fee) // max(1, len(winners))
    lines = [f"💰 Банк {fm(pot)} · комиссия 5% ({fm(fee)}) · каждому вышедшему: {fm(share)}"]
    ach_any = False
    for uid in winners:
        await b.give_money(uid, share, f"durak_win:{room['id']}")
        await b.quest_progress(uid, "durak_win")
        if await b.grant_ach(uid, "durak_win"):
            ach_any = True
        lines.append(f"🎁 {ln_s.get(uid, '')}: +{fm(share)}")
    if state.get("loser"):
        lines.append(f"💀 Дурак: {ln_s.get(state['loser'], '')} — банк не получает")
    if ach_any:
        lines.append("🏆 Победители получили достижение «Козырной туз»")
    await b.db.x("UPDATE pch_durak_rooms SET status='done',updated=? WHERE id=?", (now(), room["id"]))
    return "\n".join(lines)


async def _durak_commit(b, room, state, turn_until, names, ln_s, events):
    if state.get("ended") and room["status"] == "playing":
        events.append(await _durak_payout(b, room, state, ln_s))
    await _durak_save(b, room["id"], state, 0 if state.get("ended") else turn_until)


async def durak_do_move(b, rid, uid, action, card=None, target=None):
    async with b.durak_locks[rid]:
        room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
        if not room or room["status"] != "playing":
            return "❌ Эта партия не идёт (комната не найдена или уже завершена)."
        g = await b.db.q1("SELECT * FROM pch_durak_games WHERE room_id=?", (rid,))
        if not g:
            return "❌ Состояние партии не найдено."
        state = json.loads(g["state"])
        names, ln_s = await _durak_names(b, state["players"])
        events, turn_until, err = [], g["turn_until"] or 0, None
        turn_until = _d_process_timeouts(state, turn_until, names, events)
        if not state.get("ended"):
            try:
                _d_apply(state, uid, action or "play", card, target, events, names)
            except ValueError as e:
                err = str(e)
        if err is None and not events:
            events.append("🃏 Ход сделан")
        # после успешного хода таймер всегда новый; ошибочная попытка таймер НЕ сбрасывает
        fresh_turn_until = 0 if state.get("ended") else (now() + DURAK_TURN_SECONDS if err is None else (turn_until or now() + DURAK_TURN_SECONDS))
        await _durak_commit(b, room, state, fresh_turn_until, names, ln_s, events)
        need_announce = bool(events) and not err or bool(events)
        event_text = "\n".join(events)
    if need_announce and event_text:
        await durak_announce(b, room, state, event_text, names, ln_s)
    return (event_text + (f"\n❌ {err}" if err else "")).lstrip("\n")



async def durak_send_hand(b, rid, uid):
    room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=?", (rid,))
    if not room:
        return "❌ Комнаты с таким номером нет."
    if room["status"] != "playing":
        text, _ = await durak_room_text(b, room)
        return text
    g = await b.db.q1("SELECT * FROM pch_durak_games WHERE room_id=?", (rid,))
    state = json.loads(g["state"])
    names, ln_s = await _durak_names(b, state["players"])
    if uid not in state["players"]:
        return "❌ Вы не участник этой партии."
    u = await b.user(uid)
    txt = (f"🃏 Комната #{rid}\n{durak_phase_hint(state, uid, ln_s)}\n{durak_hand_text(state, uid)}\n"
           f"⏱ На ход осталось: {fdur(g['turn_until'] - now())}")
    await b.send(uid, txt, img_data=durak_hand_image(room, state, uid, u["name"]), ikb=durak_move_buttons(rid, state, uid))
    return f"🃏 Комната #{rid}: карты отправил в личку. {durak_phase_hint(state, uid, ln_s)}"


async def durak_tick(b):
    # истёкшие таймеры ходов
    for g in await b.db.q("SELECT room_id,turn_until FROM pch_durak_games WHERE turn_until>0 AND turn_until<?", (now(),)):
        rid = g["room_id"]
        async with b.durak_locks[rid]:
            room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=? AND status='playing'", (rid,))
            if not room:
                continue
            gg = await b.db.q1("SELECT * FROM pch_durak_games WHERE room_id=?", (rid,))
            if not gg or not gg["turn_until"] or gg["turn_until"] >= now():
                continue
            state = json.loads(gg["state"])
            names, ln_s = await _durak_names(b, state["players"])
            events = []
            turn_until = _d_process_timeouts(state, gg["turn_until"], names, events)
            await _durak_commit(b, room, state, turn_until, names, ln_s, events)
        if events:
            await durak_announce(b, room, state, "\n".join(events), names, ln_s)
    # комнаты ожидания, которые так и не стартовали за час, — отмена с возвратом
    for room in await b.db.q("SELECT * FROM pch_durak_rooms WHERE status='waiting' AND created<?", (now() - 3600,)):
        rid = room["id"]
        async with b.durak_locks[rid]:
            room = await b.db.q1("SELECT * FROM pch_durak_rooms WHERE id=? AND status='waiting'", (rid,))
            if not room:
                continue
            players = await _durak_players(b, rid)
            await _durak_cancel_locked(b, room, players)
        msg = f"⏳ Комната #{rid} закрыта: за час так и не началась игра. Ставки возвращены."
        await b.send(room["peer_id"], msg)
        for uid in players:
            if uid != room["peer_id"]:
                await b.send(uid, msg)


def durak_help_text():
    return ("🃏 ДУРАК — правила и команды\n━━━━━━━━━━━━━━\n"
            "Комната: /дурак создать <ставка> [макс:2-4] [пароль:xxx] [название] · /дурак список [слово] · /дурак войти <№> [пароль:xxx]\n"
            "Старт (создатель): /дурак начать · Выйти до старта: /дурак выйти (ставка вернётся)\n"
            "Карты и кнопки ходов бот шлёт каждому в личку, стол — новым фото в чат комнаты после каждого хода.\n"
            "Ходы (в личке, в свой ход; на каждый — 3 минуты):\n"
            "• /дурак сходить <номер карты> [или 10♥] — атаковать/подкинуть\n"
            "• /дурак бить <номер карты> — побить первую подходящую пару; точнее: /дурак бить <№пары> <номер карты>\n"
            "• /дурак взять — защитник забирает карты со стола\n"
            "• /дурак пас — пропускает подкидывание (последний пас = отбой)\n"
            "Правила: не-переводной дурак, 36 карт, по 6 на руках, добор до 6 после боя, "
            "подкидывать можно ранги со стола и не больше пар, чем было карт у защитника в начале боя. "
            "Козырь — нижняя карта колоды. Вышедшие без карт делят банк (минус 5%), оставшийся с картами — дурак.")


@command("дурак", "durak")
async def h_durak(b, c):
    a = c.args
    sub = a[0].lower() if a else ""
    rest = a[1:]
    if sub in ("помощь", "help", "правила"):
        return await c.reply(durak_help_text())
    if sub in ("создать", "create", "новая"):
        if not rest:
            return await c.reply(durak_create_help())
        stake = parse_amount(rest[0])
        if not stake or stake < 100:
            return await c.reply("❌ Укажите ставку (минимум 100🍯, максимума нет): /дурак создать 5000\n" + durak_create_help())
        max_players, password, title_parts, got_max = 4, "", [], False
        i = 1
        while i < len(rest):
            tok, low = rest[i], rest[i].lower()
            if low.startswith("пароль:"):
                password = tok.split(":", 1)[1].strip()[:20]
            elif low.startswith(("макс:", "макс=")):
                try:
                    max_players = int(low.replace("макс:", "").replace("макс=", ""))
                    got_max = True
                except ValueError:
                    return await c.reply("❌ Максимум игроков — от 2 до 4: макс:3")
            elif tok.isdigit() and 2 <= int(tok) <= 4 and not got_max and not title_parts:
                max_players, got_max = int(tok), True
            else:
                title_parts = rest[i:]
                break
            i += 1
        if not (2 <= max_players <= 4):
            return await c.reply("❌ Максимум игроков — от 2 до 4 (колода 36 карт): макс:3")
        title = " ".join(title_parts).strip()[:40] or f"Дурак на {fm(stake)}"
        return await c.reply(await durak_create_room(b, c.uid, c.peer, stake, max_players, password, title))
    if sub in ("список", "комнаты", "list", "поиск"):
        text, kb = await durak_lobby(b, c.uid, " ".join(rest))
        return await c.reply(text, ikb=kb)
    if sub in ("войти", "join", "вход"):
        if not rest:
            return await c.reply("Использование: /дурак войти <№ комнаты> [пароль:xxx] · список: /дурак список")
        password, query_parts = "", []
        for tok in rest:
            if tok.lower().startswith("пароль:"):
                password = tok.split(":", 1)[1].strip()
            else:
                query_parts.append(tok)
        query = " ".join(query_parts).strip()
        if query.isdigit():
            return await c.reply(await durak_join(b, int(query), c.uid, password))
        rows = await b.db.q("SELECT * FROM pch_durak_rooms WHERE status='waiting'")
        exact = [r for r in rows if (r["title"] or "").lower() == query.lower()]
        found = exact or [r for r in rows if query.lower() in (r["title"] or "").lower()]
        if len(found) != 1:
            return await c.reply("❌ Комната по названию не найдена однозначно. Список: /дурак список")
        return await c.reply(await durak_join(b, found[0]["id"], c.uid, password))
    if sub in ("начать", "старт", "start", "выйти", "покинуть", "leave", "закрыть", "отмена", "cancel"):
        mine = await _durak_my_room(b, c.uid)
        rid = int(rest[0]) if rest and rest[0].isdigit() else (mine["id"] if mine else 0)
        if not rid:
            return await c.reply("❌ У вас нет активной комнаты дурака. Создать: /дурак создать <ставка>")
        if sub in ("начать", "старт", "start"):
            return await c.reply(await durak_start_room(b, rid, c.uid))
        return await c.reply(await durak_leave(b, rid, c.uid))
    if sub in ("статус", "состояние", "рука", "карты"):
        mine = await _durak_my_room(b, c.uid)
        rid = int(rest[0]) if rest and rest[0].isdigit() else (mine["id"] if mine else 0)
        if not rid:
            return await c.reply("❌ У вас нет активной комнаты дурака.")
        return await c.reply(await durak_send_hand(b, rid, c.uid))
    if sub in ("сходить", "ходить", "бросить", "играть", "бить", "отбить", "взять", "забрать", "пас", "отбой"):
        mine = await _durak_my_room(b, c.uid)
        if not mine or mine["status"] != "playing":
            return await c.reply("❌ Активной партии нет. Комнаты: /дурак список")
        rid = mine["id"]
        g = await b.db.q1("SELECT * FROM pch_durak_games WHERE room_id=?", (rid,))
        state = json.loads(g["state"]) if g else None
        if sub in ("взять", "забрать"):
            return await c.reply(await durak_do_move(b, rid, c.uid, "take"))
        if sub in ("пас", "отбой"):
            return await c.reply(await durak_do_move(b, rid, c.uid, "pass"))
        if sub in ("бить", "отбить"):
            if len(rest) == 1:
                card = _d_parse_selector(state, c.uid, rest[0]) if state else None
                return await c.reply(await durak_do_move(b, rid, c.uid, "play", card=card))
            if len(rest) >= 2 and rest[0].isdigit():
                card = _d_parse_selector(state, c.uid, rest[1]) if state else None
                return await c.reply(await durak_do_move(b, rid, c.uid, "play", card=card, target=int(rest[0])))
            return await c.reply("Использование: /дурак бить <номер карты> или /дурак бить <№пары> <номер карты>")
        if not rest:
            return await c.reply("Использование: /дурак сходить <номер карты или карта вида 10♥>")
        card = _d_parse_selector(state, c.uid, rest[0]) if state else None
        return await c.reply(await durak_do_move(b, rid, c.uid, "play", card=card))
    # голый /дурак
    mine = await _durak_my_room(b, c.uid)
    if mine:
        text, _ = await durak_room_text(b, mine)
        rows_kb = []
        if mine["status"] == "waiting" and mine["creator"] == c.uid:
            rows_kb.append([("🚀 Начать игру", {"cmd": "durak_act", "act": "start", "room": mine["id"]}, "positive"),
                            ("❌ Закрыть", {"cmd": "durak_act", "act": "cancel", "room": mine["id"]}, "negative")])
        elif mine["status"] == "waiting":
            rows_kb.append([("🚪 Выйти", {"cmd": "durak_act", "act": "leave", "room": mine["id"]}, "secondary")])
        elif mine["status"] == "playing":
            rows_kb.append([("🃏 Мои карты", {"cmd": "durak_act", "act": "status", "room": mine["id"]}, "primary")])
        return await c.reply(text + "\n\n"
                             + ("Ходы — кнопками/командами в личке с ботом: /дурак помощь" if mine["status"] == "playing" else ""),
                             ikb=ikb(rows_kb) if rows_kb else None)
    text, kb = await durak_lobby(b, c.uid)
    await c.reply(text, ikb=kb)


@command("phototest", "фототест")
async def h_phototest(b, c):
    if not await b.owner_only(c):
        return
    b.media_off, b.photo_err = 0.0, ""
    b.media.pop("help", None)
    await b.db.x("DELETE FROM pch_media WHERE key='help'")
    att = await b.photo("help")
    if att:
        return await c.reply(f"✅ Картинки работают: фото загружено в ВК ({att}).", "help")
    hint = ""
    if any(x in b.photo_err for x in ("VK 15", "VK 27", "VK 7", "VK 5")):
        hint = ("\n\n👉 У токена сообщества нет права «Фотографии». Управление → Работа с API → Ключи доступа → "
                "создайте новый ключ с правом «Фотографии» (и «Сообщения»), подставьте его в VK_TOKEN и перезапустите бота.")
    await c.reply(f"❌ Фото не загрузилось.\nПричина: {b.photo_err or 'неизвестно'}{hint}")


@command("fixposts", "постыфикс", "постфикс", "приписка")
async def h_fixposts(b, c):
    if not await b.owner_only(c):
        return
    if b.fixing:
        return await c.reply("⏳ Уже выполняется, дождитесь отчёта.")
    lim = int(c.args[0]) if c.args and c.args[0].isdigit() else 0
    b.fixing = True
    b.spawn(b.fix_all(lim, c.uid))
    await c.reply(f"🛠 Добавляю приписку «{POST_SUFFIX}» {'к первым ' + str(lim) + ' постам' if lim else 'ко всем постам'} сообщества. "
                  f"Пришлю отчёт.")


# ═════════════════════════ Картинки команд (JPEG 800×400)
# Файлы лежат в папке images/ рядом с main.py: images/<ключ>.jpg (help, profile, bonus, …).
# Загружаются в ВК один раз при первом использовании; id вложений хранятся в таблице media.
# Чтобы заменить картинку — подставьте свой JPEG в images/: бот сам перезагрузит его в ВК (сигнатура — хеш файла).
IMAGES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
_IMG_CACHE = {}


def load_image(key):
    """Содержимое файла images/<key>.jpg или None, если картинки нет."""
    if key in _IMG_CACHE:
        return _IMG_CACHE[key]
    try:
        with open(os.path.join(IMAGES_DIR, f"{key}.jpg"), "rb") as f:
            data = f.read()
    except OSError:
        data = None
    _IMG_CACHE[key] = data
    return data


# ═════════════════════════ Запуск ═════════════════════════
async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as http:
        bot = Bot(http)
        # Хостингу нужен открытый порт: здесь же принимаем Callback API от ВК
        app = web.Application()
        app.router.add_post("/", bot.callback)
        app.router.add_post("/vk", bot.callback)
        # Статический сайт законов: index.html/style.css/app.js и txt-документы
        _base = os.path.dirname(os.path.abspath(__file__))

        def _file(fname):
            async def handler(request):
                return web.FileResponse(os.path.join(_base, fname))

            return handler

        for _fname in ("index.html", "style.css", "app.js", "zakons.txt",
                       "pravo_ustav.txt", "police_ustav.txt", "bol_ustav.txt", "smi_ustav.txt"):
            app.router.add_get("/" + _fname, _file(_fname))
        app.router.add_get("/", _file("index.html"))
        app.router.add_get("/health", lambda r: web.Response(text="🐝 Пчелка работает"))
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
        await bot.setup()
        bot.spawn(bot.notify_loop())
        bot.spawn(bot.durak_loop())
        bot.spawn(faction_loop(bot))
        if VK_CONFIRM:
            log.info("Режим: Callback API")
            await asyncio.Event().wait()
        log.info("Режим: Long Poll")
        await bot.poll()


if __name__ == "__main__":
    asyncio.run(main())
