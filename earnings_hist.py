# -*- coding: utf-8 -*-
"""财报历史统计：超预期概率 + 财报后股价波动（带本地缓存）"""
import os, json, time, urllib.request, threading
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.environ.get('CACHE_DIR', os.path.join(BASE, 'data'))
HIST = os.path.join(CACHE_DIR, 'earnings_hist.json')
REV = os.path.join(CACHE_DIR, 'earnings_rev.json')
FIN = os.path.join(CACHE_DIR, 'earnings_fin.json')
KLINE = os.path.join(CACHE_DIR, 'daily_k.json')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                    '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
      'Accept': 'application/json', 'Accept-Language': 'en-US,en;q=0.9'}
NAD = dict(UA); NAD.update({'Origin': 'https://www.nasdaq.com', 'Referer': 'https://www.nasdaq.com/'})

_LOCK = threading.Lock()


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return {}

def _save(p, d):
    with _LOCK:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + '.tmp'
        json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        os.replace(tmp, p)

def _get(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'ignore')

# ---------------- 超预期历史（缓存 7 天） ----------------
def surprise(sym, max_age_days=7):
    cache = _load(HIST)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return rec.get('rows', [])
    rows = []
    try:
        js = json.loads(_get(f'https://api.nasdaq.com/api/company/{sym}/earnings-surprise', NAD))
        t = (js.get('data') or {}).get('earningsSurpriseTable') or {}
        for r in (t.get('rows') or []):
            try:
                rows.append(dict(
                    qtr=r.get('fiscalQtrEnd'),
                    date=r.get('dateReported'),
                    eps=float(r.get('eps')) if r.get('eps') not in (None, '') else None,
                    cons=float(str(r.get('consensusForecast')).replace('$', '')) if r.get('consensusForecast') else None,
                    surp=float(r.get('percentageSurprise')) if r.get('percentageSurprise') not in (None, '') else None,
                ))
            except Exception:
                continue
    except Exception:
        rows = []
    cache[sym] = {'ts': time.time(), 'rows': rows}
    _save(HIST, cache)
    time.sleep(0.15)
    return rows

def beat_stats(rows):
    """返回 (超预期次数, 总次数, 平均超预期%)"""
    valid = [r for r in rows if r['surp'] is not None]
    if not valid:
        return None
    beats = sum(1 for r in valid if r['surp'] > 0)
    avg = sum(r['surp'] for r in valid) / len(valid)
    return beats, len(valid), avg

# ---------------- 日线（缓存 1 天） ----------------
def closes(sym, days=400, max_age_days=1):
    """OKX 合成合约日线收盘价，返回 {'YYYY-MM-DD': close}"""
    cache = _load(KLINE)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return rec.get('data', {})
    inst = f'{sym}-USDT-SWAP'
    data, end = {}, None
    try:
        while len(data) < days:
            u = f'https://www.okx.com/api/v5/market/history-candles?instId={inst}&bar=1D&limit=100'
            if end:
                u += f'&after={end}'
            js = json.loads(_get(u, UA))
            d = js.get('data') or []
            if not d:
                break
            for row in d:
                ts = int(row[0])
                day = datetime.utcfromtimestamp(ts / 1000).strftime('%Y-%m-%d')
                data[day] = float(row[4])
            end = int(d[-1][0]) - 1
            time.sleep(0.12)
    except Exception:
        pass
    cache[sym] = {'ts': time.time(), 'data': data}
    _save(KLINE, cache)
    return data

def _d(s):
    """'11/2/2026' -> date"""
    try:
        m, d, y = s.split('/')
        return datetime(int(y), int(m), int(d)).date()
    except Exception:
        return None

def move_stats(sym, rows, after_hours=True, lookback=6):
    """统计历史财报后的股价波动。after_hours=True 表示盘后发布，看次日"""
    px = closes(sym)
    if not px:
        return None
    keys = sorted(px.keys())
    idx = {k: i for i, k in enumerate(keys)}
    moves = []
    for r in rows[:lookback]:
        d = _d(r.get('date') or '')
        if not d:
            continue
        # 找到报告日（或之前最近一个交易日）的索引
        base_day = d.strftime('%Y-%m-%d')
        j = idx.get(base_day)
        if j is None:
            prior = [k for k in keys if k <= base_day]
            if not prior:
                continue
            j = idx[prior[-1]]
        # 盘后：前一日收盘 → 次日收盘；盘前：前一日收盘 → 当日收盘
        if after_hours:
            if j - 1 < 0 or j + 1 >= len(keys):
                continue
            p0, p1 = px[keys[j-1]], px[keys[j+1]]
        else:
            if j - 1 < 0:
                continue
            p0, p1 = px[keys[j-1]], px[keys[j]]
        if p0 > 0:
            moves.append((p1 / p0 - 1) * 100)
    if not moves:
        return None
    return dict(n=len(moves), avg=sum(moves)/len(moves),
                worst=min(moves), best=max(moves),
                avg_abs=sum(abs(m) for m in moves)/len(moves))

def all_stats(sym, time_hint=''):
    """一次拿全：超预期概率 + 财报后波动"""
    rows = surprise(sym)
    out = {}
    bs = beat_stats(rows)
    if bs:
        out['beat'] = bs
    mv = move_stats_multi(sym, rows, after_hours=('after' in time_hint or not time_hint))
    if mv:
        out['move'] = mv
    out['n_hist'] = len(rows)
    return out

# ---------------- 多窗口波动 ----------------
def _find_idx(keys, idx, day_str):
    """返回 day_str 对应的索引（找不到就取最近的更早交易日）"""
    j = idx.get(day_str)
    if j is not None:
        return j
    prior = [k for k in keys if k <= day_str]
    return idx[prior[-1]] if prior else None

def move_stats_multi(sym, rows, after_hours=True, lookback=6):
    """对称窗口：前后1日、前后3日。避开盘前/盘后与的时区差异。
       win1 = 财报日前一收盘 -> 后一收盘
       win3 = 财报日前三收盘 -> 后三收盘
       pre1 = 前二收盘 -> 前一收盘（作对照：财报前的常态）"""
    px = closes(sym)
    if not px:
        return None
    keys = sorted(px.keys())
    idx = {k: i for i, k in enumerate(keys)}
    acc = {k: [] for k in ('pre1', 'win1', 'win3')}
    for r in rows[:lookback]:
        d = _d(r.get('date') or '')
        if not d:
            continue
        j = _find_idx(keys, idx, d.strftime('%Y-%m-%d'))
        if j is None:
            continue
        if j - 1 >= 0 and j + 1 < len(keys):
            acc['win1'].append((px[keys[j+1]] / px[keys[j-1]] - 1) * 100)
        if j - 3 >= 0 and j + 3 < len(keys):
            acc['win3'].append((px[keys[j+3]] / px[keys[j-3]] - 1) * 100)
        if j - 2 >= 0:
            acc['pre1'].append((px[keys[j-1]] / px[keys[j-2]] - 1) * 100)
    if not acc['win1']:
        return None
    out = {k: (sum(v) / len(v)) for k, v in acc.items() if v}
    v1 = acc['win1']
    out['n'] = len(v1)
    out['avg'] = out['win1']
    out['worst'] = min(v1)
    out['best'] = max(v1)
    out['avg_abs'] = sum(abs(x) for x in v1) / len(v1)
    return out

# ---------------- 季度营收（实际值） ----------------
def revenue(sym, max_age_days=7):
    """返回 (最新季营收, 环比%, 季度标签)；取不到返回 None"""
    cache = _load(REV)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return tuple(rec['v']) if rec.get('v') else None
    val = None
    try:
        js = json.loads(_get(f'https://api.nasdaq.com/api/company/{sym}/financials?frequency=2', NAD))
        t = (js.get('data') or {}).get('incomeStatementTable') or {}
        hd = t.get('headers') or {}
        periods = [hd.get(f'value{i}') for i in range(2, 6)]
        row = next((r for r in (t.get('rows') or []) if r.get('value1') == 'Total Revenue'), None)
        if row:
            def n(k):
                v = str(row.get(k, '')).replace('$', '').replace(',', '')
                try:
                    return float(v)
                except Exception:
                    return None
            v2, v3 = n('value2'), n('value3')
            if v2:
                qoq = (v2 / v3 - 1) * 100 if v3 else None
                val = (v2, qoq, periods[0])
    except Exception:
        val = None
    cache[sym] = {'ts': time.time(), 'v': val}
    _save(REV, cache)
    time.sleep(0.15)
    return val

# ---------------- 利润率（实际，4 个季度） ----------------
def profit_margin(sym, max_age_days=7):
    """返回 dict(latest=%, prev=%, yoy=%, hist=[...])"""
    cache = _load(FIN)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return rec.get('v')
    out = None
    try:
        js = json.loads(_get(f'https://api.nasdaq.com/api/company/{sym}/financials?frequency=2', NAD))
        t = (js.get('data') or {}).get('financialRatiosTable') or {}
        rows = t.get('rows') or []
        def getrow(name):
            return next((r for r in rows if r.get('value1') == name), None)
        def pct(row, k):
            v = str(row.get(k, '')).replace('%', '') if row else ''
            try:
                return float(v)
            except Exception:
                return None
        pm = getrow('Profit Margin')
        gm = getrow('Gross Margin')
        hist = [pct(pm, f'value{i}') for i in range(2, 6)]     # 新->旧
        ghist = [pct(gm, f'value{i}') for i in range(2, 6)]
        hist = [h for h in hist if h is not None]
        if hist:
            latest = hist[0]
            prev = hist[1] if len(hist) > 1 else None
            yoy = hist[3] if len(hist) > 3 else None
            out = dict(latest=latest, prev=prev, yoy=yoy,
                       gross=ghist[0] if ghist else None,
                       hist=[round(h, 1) for h in reversed(hist)])
    except Exception:
        out = None
    cache[sym] = {'ts': time.time(), 'v': out}
    _save(FIN, cache)
    time.sleep(0.15)
    return out

# ---------------- 前瞻市盈率 ----------------
PE = os.path.join(CACHE_DIR, 'earnings_pe.json')

def forward_pe(sym, max_age_days=2):
    """P/E = 最新价 / 下一个财年的一致预期 EPS"""
    cache = _load(PE)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return rec.get('v')
    out = None
    try:
        px = closes(sym)
        price = px[sorted(px.keys())[-1]] if px else None
        js = json.loads(_get(f'https://api.nasdaq.com/api/analyst/{sym}/earnings-forecast', NAD))
        yf = ((js.get('data') or {}).get('yearlyForecast') or {}).get('rows') or []
        eps = fy = None
        for r in yf:
            e = r.get('consensusEPSForecast')
            try:
                e = float(str(e).replace('$', '').replace(',', ''))
            except Exception:
                continue
            if e and e > 0:
                eps = e
                fy = r.get('fiscalEnd')
                break
        if price and eps:
            out = dict(pe=price / eps, price=price, eps=eps, fy=fy)
    except Exception:
        out = None
    cache[sym] = {'ts': time.time(), 'v': out}
    _save(PE, cache)
    time.sleep(0.15)
    return out

# ---------------- 预估下次财报日 ----------------
def estimate_next(sym):
    """用「去年同季度公布日 +1 年」推算下一次财报日。
       返回 (date, 依据说明) 或 None。仅用于日历里查不到的公司。"""
    from datetime import date
    rows = surprise(sym)
    if len(rows) < 3:
        return None
    today = date.today()
    cands = []
    for r in rows:
        d = _d(r.get('date') or '')
        if not d:
            continue
        try:
            c = d.replace(year=d.year + 1)
        except ValueError:          # 2/29
            c = d.replace(year=d.year + 1, day=28)
        if c >= today:
            cands.append((c, d))
    if not cands:
        return None
    c, base = min(cands, key=lambda x: x[0])
    return c, base
