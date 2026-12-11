# -*- coding: utf-8 -*-
"""SEC 备案监控：抓财报日历抓不到的东西 —— 延期提交（NT 10-Q/NT 10-K）"""
import os, json, time, urllib.request, threading
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.environ.get('CACHE_DIR', os.path.join(BASE, 'data'))
CACHE = os.path.join(CACHE_DIR, 'sec.json')
CIK_FILE = os.path.join(CACHE_DIR, 'sec_cik.json')

H = {'User-Agent': 'earnings-alert research@example.com',
     'Accept': 'application/json', 'Accept-Encoding': 'identity'}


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


def _get(u, timeout=30):
    req = urllib.request.Request(u, headers=H)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'ignore')


def cik_map(max_age_days=30):
    """ticker -> CIK"""
    rec = _load(CIK_FILE)
    if rec.get('ts') and time.time() - rec['ts'] < max_age_days * 86400:
        return rec.get('map', {})
    m = {}
    try:
        d = json.loads(_get('https://www.sec.gov/files/company_tickers.json'))
        for v in d.values():
            t = (v.get('ticker') or '').upper()
            if t:
                m[t] = int(v['cik_str'])
    except Exception:
        return {}
    _save(CIK_FILE, {'ts': time.time(), 'map': m})
    return m


LATE_FORMS = ('NT 10-Q', 'NT 10-K', 'NT 20-F', '12b-25')


def check(sym, max_age_days=7):
    """返回 dict 或 None：
       late     最近一次延期通知 (form, date)
       last_period  最近一次正式 10-Q/10-K (form, filingDate, reportDate)
       unreported   True = 通知已发但仍未见正式报表
    """
    cache = _load(CACHE)
    rec = cache.get(sym)
    if rec and time.time() - rec.get('ts', 0) < max_age_days * 86400:
        return rec.get('v')

    out = None
    try:
        cik = cik_map().get(sym.upper())
        if cik:
            js = json.loads(_get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json'))
            r = js['filings']['recent']
            forms = r['form']; fdates = r['filingDate']; rdates = r['reportDate']
            late = None; last = None
            for i in range(len(forms)):
                f = forms[i]
                if late is None and f in LATE_FORMS:
                    late = (f, fdates[i])
                if last is None and f in ('10-Q', '10-K'):
                    last = (f, fdates[i], rdates[i])
                if late and last:
                    break
            if late:
                # 通知之后有没有补交 10-Q/10-K
                filled = False
                if last and last[1] > late[1]:
                    filled = True
                out = dict(late=late, last=last, unreported=not filled)
    except Exception:
        out = None

    cache[sym] = {'ts': time.time(), 'v': out}
    _save(CACHE, cache)
    time.sleep(0.15)
    return out


def scan(symbols, workers=8):
    """扫描一组代码（并发），只返回有异常（延迟提交）的"""
    cik_map()                      # 预热，避免并发时重复拉映射
    def one(s):
        try:
            return s, check(s)
        except Exception:
            return s, None
    hits = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for s, a in ex.map(one, symbols):
            if a and a.get('late') and a.get('unreported'):
                hits.append((s, a))
    return hits

from datetime import datetime, timedelta

def deadline_info(a):
    """根据最近已提交的 10-Q 报告期，推算下一个季度末与补交截止日。
       10-Q 法定周期：大加速申报人 = 季度结束后 40 天
       NT 10-Q 宽限：额外 5 个日历日
    """
    from datetime import date
    if not a or not a.get('last'):
        return None
    try:
        f, fd, rd = a['last']
        if not rd:
            return None
        y, m, d = [int(x) for x in rd.split('-')]
        last_end = date(y, m, d)
        nxt_end = last_end + timedelta(days=91)      # 下一个季度末（近似）
        due = nxt_end + timedelta(days=40)           # 10-Q 法定截止
        grace = due + timedelta(days=5)              # NT 10-Q 宽限 5 天
        today = date.today()
        return dict(next_end=nxt_end, due=due, grace=grace,
                    days_left=(grace - today).days)
    except Exception:
        return None
