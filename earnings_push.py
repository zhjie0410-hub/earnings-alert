#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
美股财报日历 · 每日推送（含 3 个月时间轴）

数据源：Alpha Vantage 3 个月日历（免 key）+ Nasdaq 详细字段（免 key）
监控：你在 OKX 交易过的美股品种（自动提取）+ watchlist.txt 手动补充
推送：PushPlus（token 从 .env 读）

用法：
  python earnings_push.py --dry                 # 只看，不推
  python earnings_push.py --push                # 推到微信
  python earnings_push.py --push --detail 7     # 7 天内详细，其余只列时间轴
"""
import os, sys, json, csv, io, argparse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta, timezone
import earnings_hist as H
import earnings_view as V
from concurrent.futures import ThreadPoolExecutor
import sec_filings as SEC

BASE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.environ.get('ENV_FILE', os.path.join(BASE, '.env'))
ORDERS_CSV = os.path.join(BASE, 'orders_enriched.csv')     # 可选：本地成交导出
WATCH_EXTRA = os.path.join(BASE, 'watchlist.txt')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                    '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
      'Accept': 'application/json, text/plain, */*', 'Accept-Language': 'en-US,en;q=0.9'}
NAD = dict(UA); NAD.update({'Origin': 'https://www.nasdaq.com', 'Referer': 'https://www.nasdaq.com/'})
OK = dict(UA); OK.update({'Accept': 'application/json'})
TZ_CN = timezone(timedelta(hours=8))
WD = '一二三四五六日'

FAKE = {'SPCX', 'SNXX', 'OPENAI', 'ANTHROPIC', 'ZHIPU', 'UNITREE', 'MUU', 'KIOXIA',
        'SKHYNIX', 'XAU', 'XAG', 'CL', 'NG', 'COPPER', 'BTC', 'ETH', 'OKB', 'SOL',
        'XRP', 'BNB', 'DOGE', 'XAMD', 'SAMSUNG', 'CXMT', 'KR200', 'EWY', 'EWJ',
        'KORU', 'QQQ', 'SPY', 'US500', 'NAS100'}

def load_env():
    if os.path.exists(ENV_PATH):
        for line in open(ENV_PATH, encoding='utf-8', errors='ignore'):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'ignore')

def watchlist():
    syms = set()
    if os.path.exists(ORDERS_CSV):
        for row in csv.DictReader(open(ORDERS_CSV, encoding='utf-8-sig')):
            s = (row.get('交易品种') or '').strip()
            if '-USDT-SWAP' in s:
                syms.add(s.split('-')[0].upper())
    syms -= FAKE
    if os.path.exists(WATCH_EXTRA):
        for line in open(WATCH_EXTRA, encoding='utf-8'):
            t = line.strip().upper()
            if t and not t.startswith('#'):
                syms.add(t)
    return sorted(syms)

def nasdaq_day(day):
    try:
        js = json.loads(get(f'https://api.nasdaq.com/api/calendar/earnings?date={day}', NAD))
        return (js.get('data') or {}).get('rows') or []
    except Exception:
        return []

def av_calendar():
    """Alpha Vantage 3 个月日历（免 key），失败返回 None"""
    try:
        raw = get('https://www.alphavantage.co/query?function=EARNINGS_CALENDAR&horizon=3month&apikey=demo')
        if raw.lstrip().startswith('{'):
            return None
        rows = list(csv.DictReader(io.StringIO(raw)))
        return rows if len(rows) > 50 else None
    except Exception:
        return None

def num(v):
    try:
        return float(str(v).replace('$', '').replace(',', ''))
    except Exception:
        return None

def money(v):
    try:
        f = float(str(v).replace('$', '').replace(',', ''))
    except Exception:
        return ''
    for u, d in [('T', 1e12), ('B', 1e9), ('M', 1e6)]:
        if abs(f) >= d:
            return f'${f/d:.0f}{u}'
    return f'${f:,.0f}'

MON = {'Jan':1,'Feb':2,'Mar':3,'Apr':4,'May':5,'Jun':6,
       'Jul':7,'Aug':8,'Sep':9,'Oct':10,'Nov':11,'Dec':12}

def period_label(p):
    """Nasdaq 的 fiscalQuarterEnding（如 Nov/2026）转中文"""
    try:
        m, y = p.split('/')
        return f'{y}年{MON[m]}月止'
    except Exception:
        return p or '未知'

_vol_cache = {}
def daily_vol(base):
    if base in _vol_cache:
        return _vol_cache[base]
    res = None
    try:
        d = json.loads(get(f'https://www.okx.com/api/v5/market/history-candles?instId={base}-USDT-SWAP'
                           f'&bar=1D&limit=100', OK))['data']
        if d:
            c = [float(x[4]) for x in d][::-1]
            r = [(c[i]/c[i-1]-1)*100 for i in range(1, len(c))]
            res = (sum(abs(x) for x in r)/len(r), min(r))
    except Exception:
        pass
    _vol_cache[base] = res
    return res

def build(wl, detail_days, max_dates=22):
    today = datetime.now(TZ_CN).date()
    dates = set()
    av = av_calendar()
    if av:
        for r in av:
            if (r.get('symbol') or '').upper() in wl:
                try:
                    d = datetime.strptime(r['reportDate'], '%Y-%m-%d').date()
                    if today <= d <= today + timedelta(days=95):
                        dates.add(d)
                except Exception:
                    pass
        src = 'Alpha Vantage'
    else:
        src = 'Nasdaq(逐日)'
        for i in range(0, 95):
            dates.add(today + timedelta(days=i))

    dates = sorted(dates)[:max_dates]
    print(f'[i] 日历源 {src}，需查 {len(dates)} 个日期')

    # 逐日查 Nasdaq（并发，单次约 6 秒，串行会很慢）
    dayrows = []
    if dates:
        def _day(d):
            try:
                return d, nasdaq_day(d.strftime('%Y-%m-%d'))
            except Exception:
                return d, []
        with ThreadPoolExecutor(max_workers=min(8, len(dates))) as ex:
            dayrows = list(ex.map(_day, dates))

    events = []
    for d, rows in dayrows:
        ds = d.strftime('%Y-%m-%d')
        for r in rows:
            sym = (r.get('symbol') or '').upper()
            if sym not in wl:
                continue
            events.append(dict(
                d=d, ds=ds, sym=sym, name=(r.get('name') or '').strip(),
                time=r.get('time') or '', eps=num(r.get('epsForecast')),
                period=r.get('fiscalQuarterEnding') or '',
                last=num(r.get('lastYearEPS')), ests=r.get('noOfEsts'),
                cap=r.get('marketCap')))
    # 日历里没有、但按历史规律即将到来的公司 -> 标记为「预估」
    have = {e['sym'] for e in events}
    today_d = datetime.now(TZ_CN).date()
    cand = [x for x in wl if x not in have]
    ests = {}
    if cand:
        def _est(sym):
            try:
                return sym, H.estimate_next(sym)
            except Exception:
                return sym, None
        with ThreadPoolExecutor(max_workers=8) as ex:
            for sym, r in ex.map(_est, cand):
                ests[sym] = r
    for sym in cand:
        est = ests.get(sym)
        if not est:
            continue
        nd, base = est
        dn = (nd - today_d).days
        if 0 <= dn <= 120 and sum(1 for x in events if x.get('estimated')) < 8:
            events.append(dict(d=nd, ds=nd.strftime('%Y-%m-%d'), sym=sym, name='',
                               time='', eps=None, last=None, ests=None, cap=None,
                               period='', estimated=True, est_base=base.strftime('%Y-%m-%d')))
    events.sort(key=lambda x: (x['d'], x['sym']))
    syms = sorted({e['sym'] for e in events})

    def enrich_one(sym):
        """一只票的全部外部数据（并发调用，各自带缓存）"""
        out = dict(vol=None, hist={}, rev=None, pm=None, pe=None)
        try:
            out['vol'] = daily_vol(sym)
        except Exception:
            pass
        try:
            out['hist'] = H.all_stats(sym, '')
            out['hist']['mv2'] = H.move_stats_multi(
                sym, H.surprise(sym), after_hours=True)
        except Exception:
            out['hist'] = {}
        for k, fn in (('rev', H.revenue), ('pm', H.profit_margin), ('pe', H.forward_pe)):
            try:
                out[k] = fn(sym)
            except Exception:
                pass
        return sym, out

    enriched = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for sym, out in ex.map(enrich_one, syms):
            enriched[sym] = out

    for e in events:
        d = enriched.get(e['sym'], {})
        e['vol'] = d.get('vol')
        e['hist'] = d.get('hist') or {}
        e['rev'] = d.get('rev')
        e['pm'] = d.get('pm')
        e['pe'] = d.get('pe')
        e['dn'] = (e['d'] - today).days
    # SEC 备案异常（财报日历抓不到的盲区：延期提交 10-Q/10-K）
    try:
        sec_alerts = SEC.scan(wl)
        for _s, _a in sec_alerts:
            try:
                _a['dl'] = SEC.deadline_info(_a)
            except Exception:
                _a['dl'] = None
    except Exception as _e:
        sec_alerts = []
    return events, src, today, sec_alerts

def render(events, detail_days, today, sec_alerts=None):
    L = [f'## 财报预警 · {today:%Y-%m-%d}（周{WD[today.weekday()]}）']
    if sec_alerts:
        L.append('')
        L.append('### ⚠️ SEC 备案异常')
        for sym, a in sec_alerts:
            form, d = a['late']
            L.append(f'- **{sym}** {d} 提交 `{form}`（延期通知）')
            if a.get('last'):
                f2, d2, r2 = a['last']
                L.append(f'  - 最近正式 {f2}：{d2}（截至 {r2}）')
            dl = a.get('dl')
            if dl:
                L.append(f'  - 应交：{dl["next_end"]:%Y年%m月}止的 10-Q')
                L.append(f'  - 补交最后期限：{dl["grace"]:%Y-%m-%d}（还剩 {dl["days_left"]} 天）')
            L.append('  - → 该季度报表**尚未正式提交**')
    if not events:
        L.append('\n未来 3 个月，你关注的品种**没有查到财报**。')
        L.append('\n> 数据可能尚未公布，临近会更新。')
        return '\n'.join(L), 0, 0

    near = [e for e in events if e['dn'] <= detail_days]
    far = [e for e in events if e['dn'] > detail_days]
    L.append(f'\n你关注的品种共有 **{len(events)} 场**财报临近。\n')

    if near:
        L.append(f'### 🔴 {detail_days} 天内（{len(near)} 场）')
        for e in near:
            tag = '🌅盘前' if 'pre' in e['time'] else ('🌙盘后' if 'after' in e['time'] else '⏰待定')
            L.append(f'\n**{e["sym"]}** {e["name"][:20]} · D-{e["dn"]} · {tag}')
            if e.get('period'):
                L.append(f'- 报告期 **{period_label(e["period"])}** 的季报')
            if e['eps'] is not None:
                s = f'- 预期EPS ${e["eps"]:.2f}'
                if e['last'] not in (None, 0):
                    yoy = (e['eps']-e['last'])/abs(e['last'])*100
                    s += f'（去年 ${e["last"]:.2f}，**{yoy:+.0f}%**）'
                    if abs(yoy) > 150:
                        s += ' ⚠️待核实'
                L.append(s)
            if e['ests']:
                L.append(f'- {e["ests"]} 位分析师覆盖' + (f' · 市值 {money(e["cap"])}' if e['cap'] else ''))
            h = e.get('hist') or {}
            if h.get('beat'):
                b, n, av = h['beat']
                star = '✅' if b >= n * 0.75 else ('⚠️' if b >= n * 0.5 else '❌')
                L.append(f'- 📊 过去 {n} 季超预期 **{b}/{n}** 次（平均 {av:+.1f}%）{star}')
            mv = h.get('move')
            if mv:
                icon = '📈' if mv['avg'] > 0 else '📉'
                L.append(f"- {icon} 财报后次日 {mv['n']} 次：均幅 **{mv['avg']:+.1f}%**，"
                         f"平均波动 {mv['avg_abs']:.1f}%，最差 **{mv['worst']:+.1f}%**")
            elif e['vol']:
                avg, worst = e['vol']
                L.append(f'- 日均波动 **{avg:.1f}%**，近一年最大单日 **{worst:+.1f}%**')

    if far:
        L.append(f'\n### 📅 后续时间轴（{len(far)} 场）')
        cur, shown = None, 0
        for e in far:
            if shown >= 18:
                L.append(f'\n_…还有 {len(far)-shown} 场未显示_')
                break
            m = f'{e["d"]:%Y-%m}'
            if m != cur:
                cur = m
                L.append(f'\n**{e["d"]:%Y年%m月}**')
            tag = '盘前' if 'pre' in e['time'] else ('盘后' if 'after' in e['time'] else '待定')
            yoy = ''
            if e['eps'] is not None and e['last'] not in (None, 0):
                y = (e['eps']-e['last'])/abs(e['last'])*100
                yoy = f' 预期${e["eps"]:.2f}（{y:+.0f}%）'
            per = e.get('period') or ''
            pl = (per.split('/')[0] + '季  ') if '/' in per else ''
            h = e.get('hist') or {}
            bm = ''
            if h.get('beat'):
                b, n, _ = h['beat']
                bm = f' {b}/{n}超'
            L.append(f'- `D-{e["dn"]:<3}` {e["d"]:%m/%d} 周{WD[e["d"].weekday()]}  '
                     f'**{e["sym"]}**  {pl}{tag}{yoy}{bm}'
                     + (' 🕐预计' if e.get('estimated') else ''))
            shown += 1

    L.append('\n---')
    L.append('> ⚠️ 财报日波动通常是日均 1.5–2 倍，建议降到 5x 以下或空仓。')
    L.append(f'> <sub>Nasdaq + Alpha Vantage · {datetime.now(TZ_CN):%H:%M} · 仅供参考</sub>')
    return '\n'.join(L), len(near), len(far)


# ==================== HTML 渲染（微信里是排版好的卡片） ====================
def _badge(text, bg, fg):
    return (f'<span style="display:inline-block;background:{bg};color:{fg};'
            f'font-size:11px;padding:2px 8px;border-radius:10px;margin-left:6px">{text}</span>')

def _yoy_span(yoy):
    if yoy is None:
        return ''
    c = '#1e8e3e' if yoy >= 0 else '#c5221f'
    return f'<span style="color:{c};font-weight:700">{yoy:+.0f}%</span>'

def render_html(events, detail_days, today):
    CSS_ROW = 'padding:5px 0;border-bottom:1px solid #f0f1f3'
    CSS_K = 'color:#8a8f98;font-size:12px'
    CSS_V = 'text-align:right;font-size:12.5px;font-weight:600;color:#1f2430'

    if not events:
        return (f'<div style="font-family:-apple-system,Helvetica,sans-serif;background:#f5f6f8;'
                f'padding:16px;border-radius:12px">'
                f'<div style="font-size:16px;font-weight:700">财报预警 · {today:%m-%d}</div>'
                f'<div style="font-size:13px;color:#666;margin-top:10px">未来 3 个月你关注的品种没有财报。</div>'
                f'</div>')

    near = [e for e in events if e['dn'] <= detail_days]
    far = [e for e in events if e['dn'] > detail_days]

    h = ['<div style="font-family:-apple-system,Helvetica,sans-serif;background:#f5f6f8;'
         'padding:14px 12px;border-radius:14px">']

    # 头部
    h.append('<div style="font-size:17px;font-weight:700;color:#111">'
             f'财报预警 · {today:%m月%d日} 周{WD[today.weekday()]}</div>')
    h.append('<div style="font-size:12px;color:#8a8f98;margin-top:3px">'
             f'你关注的品种有 <b style="color:#c5221f">{len(events)}</b> 场财报临近'
             f'（{len(near)} 场在 {detail_days} 天内）</div>')

    # 近期卡片
    for e in near:
        hh = e.get('hist') or {}
        tag = ('盘前', '#e8f0fe', '#1a73e8') if 'pre' in e['time'] else \
              (('盘后', '#fef7e0', '#b06000') if 'after' in e['time'] else ('待定', '#f1f3f4', '#5f6368'))
        urg = '#c5221f' if e['dn'] <= 3 else ('#e8710a' if e['dn'] <= 7 else '#5f6368')
        h.append(f'<div style="background:#fff;border-radius:12px;padding:12px 13px;margin-top:10px;'
                 f'border-left:4px solid {urg};box-shadow:0 1px 2px rgba(0,0,0,.04)">')
        h.append('<div style="font-size:15.5px;font-weight:700;color:#111">'
                 f'{e["sym"]}'
                 f'<span style="font-weight:400;color:#8a8f98;font-size:12px;margin-left:6px">'
                 f'{e["name"][:22]}</span>'
                 f'{_badge(tag[0], tag[1], tag[2])}'
                 f'{_badge("D-" + str(e["dn"]), "#fde8e8" if e["dn"] <= 7 else "#f1f3f4", urg)}'
                 '</div>')

        def row(k, v):
            h.append(f'<tr><td style="{CSS_ROW};{CSS_K}">{k}</td>'
                     f'<td style="{CSS_ROW};{CSS_V}">{v}</td></tr>')

        h.append('<table style="width:100%;border-collapse:collapse;margin-top:6px">')
        if e.get('period'):
            row('报告期', period_label(e['period']) + ' 季报')
        if e['eps'] is not None:
            yoy = None
            if e['last'] not in (None, 0):
                yoy = (e['eps'] - e['last']) / abs(e['last']) * 100
            row('预期 EPS', f'${e["eps"]:.2f}　{_yoy_span(yoy)}')
        if e.get('ests'):
            row('分析师', f'{e["ests"]} 位' + (f'　市值 {money(e["cap"])}' if e['cap'] else ''))
        if hh.get('beat'):
            b, n, av = hh['beat']
            mark = '✅' if b >= n * 0.75 else ('⚠️' if b >= n * 0.5 else '❌')
            row('历史超预期', f'{b}/{n} 次　<span style="color:#8a8f98;font-size:11px">均 {av:+.0f}%</span> {mark}')
        mv = hh.get('move')
        if mv:
            c = '#1e8e3e' if mv['avg'] >= 0 else '#c5221f'
            row('财报后均幅', f'<span style="color:{c}">{mv["avg"]:+.1f}%</span>　'
                          f'<span style="color:#8a8f98;font-size:11px">最差 {mv["worst"]:+.1f}% · {mv["n"]} 次</span>')
        h.append('</table></div>')

    # 时间轴表
    if far:
        h.append('<div style="font-size:13px;font-weight:700;color:#3c4043;margin:16px 0 6px">'
                 f'📅 后续时间轴（{len(far)} 场）</div>')
        h.append('<div style="background:#fff;border-radius:12px;padding:6px 12px">'
                 '<table style="width:100%;border-collapse:collapse">')
        h.append('<tr style="font-size:11px;color:#9aa0a6">'
                 '<td style="padding:6px 0">日期</td><td>代码</td><td>财季</td>'
                 '<td style="text-align:right">预期</td><td style="text-align:right">超预期</td></tr>')
        cur, shown = None, 0
        for e in far:
            if shown >= 18:
                h.append(f'<tr><td colspan="5" style="font-size:11px;color:#9aa0a6;padding:6px 0">'
                         f'…还有 {len(far)-shown} 场</td></tr>')
                break
            m = f'{e["d"]:%Y-%m}'
            if m != cur:
                cur = m
                h.append(f'<tr><td colspan="5" style="font-size:11.5px;color:#5f6368;'
                         f'font-weight:700;padding:8px 0 3px;border-top:1px solid #f0f1f3">'
                         f'{e["d"]:%Y年%m月}</td></tr>')
            tag = '盘前' if 'pre' in e['time'] else ('盘后' if 'after' in e['time'] else '待定')
            per = e.get('period') or ''
            pl = per.split('/')[0] if '/' in per else '-'
            yoy = '-'
            if e['eps'] is not None and e['last'] not in (None, 0):
                y = (e['eps'] - e['last']) / abs(e['last']) * 100
                c = '#1e8e3e' if y >= 0 else '#c5221f'
                yoy = f'<span style="color:{c}">{y:+.0f}%</span>'
            hh = e.get('hist') or {}
            bm = '-'
            if hh.get('beat'):
                b, n, _ = hh['beat']
                col = '#1e8e3e' if b >= n * 0.75 else ('#e8710a' if b >= n * 0.5 else '#c5221f')
                bm = f'<span style="color:{col}">{b}/{n}</span>'
            h.append('<tr style="font-size:12px;border-top:1px solid #f5f6f8">'
                     f'<td style="padding:6px 0;color:#5f6368">{e["d"]:%m/%d}'
                     f'<span style="color:#c8ccd2"> {tag}</span></td>'
                     f'<td style="font-weight:700;color:#111">{e["sym"]}</td>'
                     f'<td style="color:#8a8f98">{pl}</td>'
                     f'<td style="text-align:right">{yoy}</td>'
                     f'<td style="text-align:right">{bm}</td></tr>')
            shown += 1
        h.append('</table></div>')

    h.append('<div style="font-size:11px;color:#9aa0a6;margin-top:12px;line-height:1.6">'
             '⚠️ 财报日波动通常是日均 1.5–2 倍，建议降杠杆或空仓<br>'
             f'数据：Nasdaq · {datetime.now(TZ_CN):%H:%M} · 仅供参考</div>')
    h.append('</div>')
    return ''.join(h)


def push(token, title, content, template='markdown'):
    body = json.dumps({"token": token, "title": title, "content": content,
                       "template": template}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request('https://www.pushplus.plus/send', data=body,
                                 headers={'Content-Type': 'application/json', **UA}, method='POST')
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--detail', type=int, default=7, help='多少天内给详细信息')
    ap.add_argument('--format', default='html', choices=['html', 'md'])
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--push', action='store_true')
    a = ap.parse_args()
    load_env()

    wl = watchlist()
    print(f'[i] 关注 {len(wl)} 个：{" ".join(wl)}')
    events, src, today, sec_alerts = build(wl, a.detail)
    content_md, n_near, n_far = render(events, a.detail, today, sec_alerts)
    # PushPlus 硬上限 20000 字符，超了整个推送会失败 -> 自动压缩时间轴
    LIMIT = 19500
    content_html = V.render_html(events, a.detail, today, sec_alerts=sec_alerts)
    if len(content_html) > LIMIT:
        for cap in (16, 12, 9, 6, 4, 2, 0):
            content_html = V.render_html(events, a.detail, today, timeline_cap=cap, sec_alerts=sec_alerts)
            print(f'[!] 超限，压缩时间轴到 {cap} 条 -> {len(content_html)} 字符')
            if len(content_html) <= LIMIT:
                break
    if len(content_md) > LIMIT:
        content_md = content_md[:LIMIT - 80] + '\n\n（内容过长已截断）'
    content = content_html if a.format == 'html' else content_md
    print('\n' + '=' * 72)
    print(content_md)
    print('=' * 72)
    print(f'[i] 格式 {a.format}，字符数 {len(content)} / 上限 20000')
    # 同时存一份本地网页，方便浏览器查看
    try:
        _p = os.path.join(BASE, 'earnings.html')
        open(_p, 'w', encoding='utf-8').write(
            '<meta name="viewport" content="width=device-width,initial-scale=1">' + content_html)
        print('[i] 已保存', _p)
    except Exception as ex:
        print('[!] 保存 html 失败:', ex)

    if a.dry or not a.push:
        print('[dry-run] 未推送。加 --push 才会发到微信')
        return
    token = os.environ.get('PUSHPLUS_TOKEN', '').strip()
    if not token:
        print('[!] .env 缺少 PUSHPLUS_TOKEN'); sys.exit(2)
    title = f'财报预警：{n_near} 场临近 / 共 {n_near + n_far} 场'
    print('推送:', json.dumps(push(token, title, content, 'html' if a.format == 'html' else 'markdown'), ensure_ascii=False))

if __name__ == '__main__':
    main()
