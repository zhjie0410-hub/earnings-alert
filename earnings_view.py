# -*- coding: utf-8 -*-
"""财报预警 HTML 视图 v2：中文公司名 + 波动口径 + 平时波动对比"""
from datetime import datetime, timedelta

WD = '一二三四五六日'
MON2CN = {'Jan': '1月', 'Feb': '2月', 'Mar': '3月', 'Apr': '4月', 'May': '5月',
          'Jun': '6月', 'Jul': '7月', 'Aug': '8月', 'Sep': '9月', 'Oct': '10月',
          'Nov': '11月', 'Dec': '12月'}

# 中文公司名
NAME_CN = {
    'AAPL': '苹果', 'MSFT': '微软', 'NVDA': '英伟达', 'GOOGL': '谷歌', 'GOOG': '谷歌',
    'AMZN': '亚马逊', 'META': 'Meta', 'TSLA': '特斯拉', 'AMD': '超微半导体',
    'INTC': '英特尔', 'MU': '美光', 'TSM': '台积电', 'ORCL': '甲骨文', 'DELL': '戴尔',
    'ARM': '安谋', 'MRVL': '迈威尔', 'ALAB': 'Astera Labs', 'SNDK': '闪迪',
    'AVGO': '博通', 'QCOM': '高通', 'NFLX': '奈飞', 'ADBE': 'Adobe', 'CRM': 'Salesforce',
    'NOW': 'ServiceNow', 'SNOW': 'Snowflake', 'PLTR': 'Palantir', 'COIN': 'Coinbase',
    'SMCI': '超微电脑', 'ASML': '阿斯麦', 'BABA': '阿里巴巴', 'JD': '京东',
    'PDD': '拼多多', 'NIO': '蔚来', 'XPEV': '小鹏', 'LI': '理想', 'BIDU': '百度',
    'JPM': '摩根大通', 'BAC': '美国银行', 'GS': '高盛', 'MS': '摩根士丹利',
    'XOM': '埃克森美孚', 'CVX': '雪佛龙', 'KO': '可口可乐', 'PEP': '百事',
    'MCD': '麦当劳', 'SBUX': '星巴克', 'NKE': '耐克', 'DIS': '迪士尼',
    'BA': '波音', 'GE': '通用电气', 'F': '福特', 'GM': '通用汽车',
    'WMT': '沃尔玛', 'COST': '好市多', 'HD': '家得宝', 'TGT': '塔吉特',
    'V': '维萨', 'MA': '万事达', 'PYPL': 'PayPal', 'UBER': '优步', 'LYFT': 'Lyft',
    'SHOP': 'Shopify', 'SQ': 'Block', 'SPOT': 'Spotify', 'ROKU': 'Roku',
    'ZM': 'Zoom', 'DOCU': 'DocuSign', 'TWLO': 'Twilio', 'OKTA': 'Okta',
    'CRWD': 'CrowdStrike', 'PANW': 'Palo Alto', 'NET': 'Cloudflare', 'DDOG': 'Datadog',
    'MDB': 'MongoDB', 'ORCL2': '', 'IBM': 'IBM', 'CSCO': '思科', 'TXN': '德州仪器',
    'LRCX': '拉姆研究', 'AMAT': '应用材料', 'KLAC': '科磊', 'ASX': '日月光',
}

F = '-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif'

def cn_period(p):
    try:
        m, y = p.split('/')
        return f"{y[2:]}年{MON2CN.get(m, m)}"
    except Exception:
        return p or '-'

def dn_cn(dn):
    """距今天数 -> 中文"""
    if dn <= 0:
        return '今天'
    if dn == 1:
        return '明天'
    if dn == 2:
        return '后天'
    return f'{dn}天后'

def cn_name(sym, fallback=''):
    if sym in NAME_CN and NAME_CN[sym]:
        return NAME_CN[sym]
    return fallback[:14] if fallback else ''

def _rev(amt_thousand):
    """Nasdaq 营收数值以「千」为单位"""
    try:
        v = float(amt_thousand) * 1000
    except Exception:
        return '-'
    for u, d in [('T', 1e12), ('B', 1e9), ('M', 1e6)]:
        if abs(v) >= d:
            return f'${v/d:.1f}{u}'
    return f'${v:,.0f}'

def _money(v):
    try:
        f = float(str(v).replace('$', '').replace(',', ''))
    except Exception:
        return ''
    for u, d in [('T', 1e12), ('B', 1e9), ('M', 1e6)]:
        if abs(f) >= d:
            return f'${f/d:.0f}{u}'
    return f'${f:,.0f}'

def render_html(events, detail_days, today, timeline_cap=20, sec_alerts=None):
    if not events:
        return (f'<div style="font-family:{F};background:#f4f5f7;padding:18px;border-radius:14px;'
                f'font-size:15px;max-width:100%">财报预警 · {today:%m月%d日}<br>'
                f'<span style="color:#888;font-size:13px">未来 3 个月关注品种无财报</span></div>')

    near = [e for e in events if e['dn'] <= detail_days]
    far = [e for e in events if e['dn'] > detail_days]

    h = [f'<div style="font-family:{F};background:#f4f5f7;padding:16px 13px;border-radius:16px;'
         f'line-height:1.5;max-width:100%;box-sizing:border-box;word-break:break-word">']

    # 头部
    h.append('<div style="font-size:20px;font-weight:800;color:#111;letter-spacing:-.3px">财报预警</div>')
    h.append(f'<div style="font-size:13px;color:#8a8f98;margin-top:2px">'
             f'{today:%Y年%m月%d日} 周{WD[today.weekday()]}　共 '
             f'<b style="color:#c5221f">{len(events)}</b> 场</div>')

    # ---------- SEC 备案异常 ----------
    if sec_alerts:
        h.append('<div style="background:#fff1f0;border:1px solid #ffccc7;border-radius:12px;'
                 'padding:12px 13px;margin-top:12px">')
        h.append('<div style="font-size:13px;font-weight:800;color:#c5221f">'
                 '⚠️ SEC 备案异常 · 有公司欠着财报没交</div>')
        for sym, a in sec_alerts:
            form, fdate = a['late']
            dl = a.get('dl') or {}
            h.append(f'<div style="font-size:13px;color:#111;font-weight:700;margin-top:9px">'
                     f'{sym} {cn_name(sym, "")}</div>')
            if dl:
                h.append(f'<div style="font-size:11.5px;color:#3c4043;margin-top:3px">'
                         f'应交：<b>{dl["next_end"]:%Y年%m月}止</b>的 10-Q</div>')
            h.append(f'<div style="font-size:11.5px;color:#3c4043;margin-top:2px">'
                     f'{fdate} 递交 <b>NT 10-Q</b>（延期申请书，不是财报本身）</div>')
            if dl:
                left = dl['days_left']
                if left > 0:
                    tail = f'还剩 <b style="color:#c5221f">{left} 天</b>'
                elif left == 0:
                    tail = '<b style="color:#c5221f">就是今天</b>'
                else:
                    tail = f'<b style="color:#c5221f">已逾期 {abs(left)} 天</b>'
                h.append(f'<div style="font-size:11.5px;color:#3c4043;margin-top:2px">'
                         f'补交最后期限：<b>{dl["grace"]:%Y-%m-%d}</b>　{tail}</div>')
            h.append('<div style="font-size:10px;color:#b0b5bd;margin-top:5px;line-height:1.6">'
                     'NT 10-Q = 向 SEC 申请延期，此时市场还没看到完整财报。<br>'
                     '真正提交 10-Q 那天，隐藏风险才会暴露。</div>')
        h.append('</div>')

    # 14 天日历
    h.append('<div style="font-size:12px;font-weight:700;color:#5f6368;margin:16px 0 6px">'
             '未来 14 天　<span style="font-weight:400;color:#b0b5bd">暖色格 = 当天有财报</span></div>')
    days = [today + timedelta(days=i) for i in range(1, 15)]
    by_day = {}
    for e in near:
        by_day.setdefault(e['d'], []).append(e)

    # 按周一对齐：前面补空格，让 一二三四五六日 顺序固定
    pad = days[0].weekday()          # 0=周一
    cells = [None] * pad + days
    while len(cells) % 7:
        cells.append(None)
    nrows = len(cells) // 7

    # 星期表头
    h.append('<table style="width:100%;border-collapse:separate;border-spacing:3px;table-layout:fixed">')
    h.append('<tr>' + ''.join(
        f'<td style="text-align:center;font-size:10px;color:#9aa0a6;font-weight:700;padding-bottom:2px">{w}</td>'
        for w in WD) + '</tr>')
    h.append('</table>')

    for row in range(nrows):
        h.append('<table style="width:100%;border-collapse:separate;border-spacing:3px;table-layout:fixed">')
        h.append('<tr>')
        for col in range(7):
            d = cells[row * 7 + col]
            if d is None:
                h.append('<td style="padding:7px 1px;text-align:center"><div style="font-size:19px;'
                         'color:transparent;line-height:1.15">0</div>'
                         '<div style="font-size:8.5px;color:transparent">·</div></td>')
                continue
            evs = by_day.get(d, [])
            if evs:
                bg, fg = ('#fde8e8', '#c5221f') if evs[0]['dn'] <= 7 else ('#fef0d9', '#a85400')
                mark = ' '.join(e['sym'][:2] for e in evs[:2])
                h.append(f'<td style="background:{bg};border-radius:8px;padding:7px 1px;text-align:center;'
                         f'vertical-align:middle">'
                         f'<div style="font-size:19px;font-weight:900;color:{fg};line-height:1.15">{d.day}</div>'
                         f'<div style="font-size:8.5px;color:{fg};font-weight:700;letter-spacing:-.3px">{mark}</div>'
                         f'</td>')
            else:
                h.append(f'<td style="background:#fff;border-radius:8px;padding:7px 1px;text-align:center;'
                         f'vertical-align:middle">'
                         f'<div style="font-size:18px;font-weight:800;color:#9aa0a6;line-height:1.15">{d.day}</div>'
                         f'<div style="font-size:8.5px;color:transparent">·</div></td>')
        h.append('</tr></table>')

    # 近期卡片
    if near:
        h.append(f'<div style="font-size:12px;font-weight:700;color:#5f6368;margin:16px 0 6px">'
                 f'{detail_days} 天内（{len(near)} 场）</div>')
        for e in near:
            hh = e.get('hist') or {}
            urgent = e['dn'] <= 3
            bar = '#c5221f' if urgent else ('#e8710a' if e['dn'] <= 7 else '#9aa0a6')
            tagname = '盘前' if 'pre' in e['time'] else ('盘后' if 'after' in e['time'] else '待定')
            tagbg = '#e8f0fe' if 'pre' in e['time'] else ('#fef7e0' if 'after' in e['time'] else '#f1f3f4')
            tagfg = '#1a73e8' if 'pre' in e['time'] else ('#b06000' if 'after' in e['time'] else '#5f6368')

            h.append(f'<div style="background:#fff;border-radius:12px;padding:12px 13px;margin-top:8px;'
                     f'border-left:4px solid {bar}">')
            h.append('<table style="width:100%;border-collapse:collapse;table-layout:fixed"><tr>')
            h.append('<td style="vertical-align:middle">'
                     f'<span style="font-size:17px;font-weight:800;color:#111">{e["sym"]}</span>'
                     f'<span style="font-size:12px;color:#3c4043;margin-left:6px">'
                     f'{cn_name(e["sym"], e["name"])}</span></td>')
            h.append('<td style="text-align:right;vertical-align:middle;width:96px">'
                     f'<span style="display:inline-block;background:{tagbg};color:{tagfg};font-size:10px;'
                     f'padding:1px 7px;border-radius:8px">{tagname}</span> '
                     f'<span style="display:inline-block;background:{bar};color:#fff;font-size:10px;'
                     f'padding:1px 7px;border-radius:8px;font-weight:700">{dn_cn(e["dn"])}</span></td>')
            h.append('</tr></table>')

            # 第一行：季报 + 覆盖数
            meta = []
            if e.get('period'):
                meta.append(f'<span style="color:#5f6368">{cn_period(e["period"])}季报</span>')
            if e.get('ests'):
                meta.append(f'<span style="color:#9aa0a6">{e["ests"]}家覆盖</span>')
            if meta:
                h.append(f'<div style="font-size:12px;color:#3c4043;margin-top:7px">'
                         + '　·　'.join(meta) + '</div>')

            # 估值三栏：净利率 / 市盈率 / 上季营收
            def cell(label, main, sub='', color='#111', border=True):
                bd = 'border-left:1px solid #eef0f2;' if border else ''
                return ('<td style="padding:8px 2px;text-align:center;width:33%;' + bd + '">'
                        f'<div style="font-size:9.5px;color:#9aa0a6">{label}</div>'
                        f'<div style="font-size:15px;font-weight:800;color:{color};line-height:1.25">{main}</div>'
                        + (f'<div style="font-size:9px;color:#b0b5bd;margin-top:1px">{sub}</div>' if sub else '')
                        + '</td>')

            h.append('<table style="width:100%;border-collapse:collapse;margin-top:8px;'
                     'background:#fafbfc;border-radius:8px;table-layout:fixed"><tr>')
            pm = e.get('pm')
            if pm:
                y = pm.get('yoy')
                if y is not None:
                    diff = pm['latest'] - y
                    c = '#1e8e3e' if diff >= 0 else '#c5221f'
                    sub = f'去年 {y:.1f}%'
                else:
                    c, sub = '#111', ''
                h.append(cell('净利率', f'{pm["latest"]:.1f}%', sub, c, border=False))
            else:
                h.append(cell('净利率', '-', '', '#c8ccd2', border=False))

            pe_ = e.get('pe')
            if pe_ and pe_.get('pe'):
                v = pe_['pe']
                h.append(cell('预期市盈率', f'{v:.1f} 倍', '按全年预期', '#111'))
            else:
                h.append(cell('预期市盈率', '-', '', '#c8ccd2'))

            rv = e.get('rev')
            if rv:
                amt, qoq, _per = rv
                if qoq is not None:
                    c = '#1e8e3e' if qoq >= 0 else '#c5221f'
                    sub, col = f'环比 {qoq:+.1f}%', c
                else:
                    sub, col = '', '#111'
                h.append(cell('上季营收', _rev(amt), sub, col))
            else:
                h.append(cell('上季营收', '-', '', '#c8ccd2'))
            h.append('</tr></table>')

            # 三栏：历史超预期 / 前后1日 / 平时日均
            h.append('<table style="width:100%;border-collapse:collapse;margin-top:8px;'
                     'background:#fafbfc;border-radius:8px;table-layout:fixed"><tr>')
            if hh.get('beat'):
                b, n, _ = hh['beat']
                mark = '✅' if b >= n * 0.75 else ('⚠️' if b >= n * 0.5 else '❌')
                h.append('<td style="padding:8px 2px;text-align:center;width:33%">'
                         '<div style="font-size:9.5px;color:#9aa0a6">历史超预期</div>'
                         f'<div style="font-size:15px;font-weight:800;color:#111">{b}/{n} {mark}</div></td>')
            mv = hh.get('mv2') or hh.get('move')
            if mv:
                c = '#1e8e3e' if mv['win1'] >= 0 else '#c5221f'
                h.append('<td style="padding:8px 2px;text-align:center;width:34%;border-left:1px solid #eef0f2">'
                         '<div style="font-size:9.5px;color:#9aa0a6">财报前后1日</div>'
                         f'<div style="font-size:15px;font-weight:800;color:{c}">{mv["win1"]:+.1f}%</div></td>')
            if e.get('vol'):
                avg_d, _ = e['vol']
                h.append('<td style="padding:8px 2px;text-align:center;width:33%;border-left:1px solid #eef0f2">'
                         '<div style="font-size:9.5px;color:#9aa0a6">平时日均</div>'
                         f'<div style="font-size:15px;font-weight:800;color:#5f6368">{avg_d:.1f}%</div></td>')
            h.append('</tr></table>')

            # 窗口明细
            if mv and mv.get('win3') is not None:
                ratio = (mv['avg_abs'] / e['vol'][0]) if e.get('vol') and e['vol'][0] > 0 else None
                rc = '#c5221f' if (ratio or 0) >= 3 else ('#e8710a' if (ratio or 0) >= 2 else '#5f6368')
                c3 = '#1e8e3e' if mv['win3'] >= 0 else '#c5221f'
                tail = f'　平时 <b style="color:{rc}">{ratio:.1f}×</b>' if ratio else ''
                h.append(f'<div style="font-size:11px;color:#8a8f98;margin-top:6px">'
                         f'前后3日 <b style="color:{c3}">{mv["win3"]:+.1f}%</b>'
                         f'　最差 <b style="color:#c5221f">{mv["worst"]:+.1f}%</b>{tail}'
                         f'　<span style="color:#c8ccd2">n={mv["n"]}</span></div>')
            h.append('</div>')

    # 时间轴
    if far:
        h.append(f'<div style="font-size:12px;font-weight:700;color:#5f6368;margin:16px 0 6px">'
                 f'后续时间轴（{len(far)} 场）</div>')
        h.append('<div style="background:#fff;border-radius:12px;padding:4px 11px 8px">'
                 '<table style="width:100%;border-collapse:collapse;table-layout:fixed">')
        h.append('<tr style="font-size:10px;color:#9aa0a6;font-weight:700">'
                 '<td style="padding:9px 0 6px;border-bottom:1px solid #eef0f2;width:20%">日期</td>'
                 '<td style="padding:9px 0 6px;border-bottom:1px solid #eef0f2;width:34%">公司</td>'
                 '<td style="padding:9px 0 6px;border-bottom:1px solid #eef0f2;text-align:right;width:15%">净利率</td>'
                 '<td style="padding:9px 0 6px;border-bottom:1px solid #eef0f2;text-align:right;width:15%">市盈率</td>'
                 '<td style="padding:9px 0 6px;border-bottom:1px solid #eef0f2;text-align:right;width:16%">超预期</td></tr>')
        cur, shown = None, 0
        for e in far:
            if shown >= timeline_cap:
                h.append(f'<tr><td colspan="5" style="font-size:10.5px;color:#c8ccd2;padding:6px 0">'
                         f'…还有 {len(far)-shown} 场</td></tr>')
                break
            m = f'{e["d"]:%Y-%m}'
            if m != cur:
                cur = m
                h.append(f'<tr><td colspan="5" style="font-size:11px;font-weight:700;color:#9aa0a6;'
                         f'padding:9px 0 3px;border-top:1px solid #f4f5f7">{e["d"]:%Y年%m月}</td></tr>')
            tg = '盘前' if 'pre' in e['time'] else ('盘后' if 'after' in e['time'] else '待定')

            pm = e.get('pm')
            if pm:
                y = pm.get('yoy')
                c = '#111'
                if y is not None:
                    c = '#1e8e3e' if pm['latest'] >= y else '#c5221f'
                mtext = f'<span style="color:{c};font-weight:700">{pm["latest"]:.1f}%</span>'
            else:
                mtext = '<span style="color:#c8ccd2">-</span>'

            pe_ = e.get('pe')
            ptext = (f'<span style="font-weight:700">{pe_["pe"]:.1f}×</span>'
                     if pe_ and pe_.get('pe') else '<span style="color:#c8ccd2">-</span>')

            hh = e.get('hist') or {}
            bm = '<span style="color:#c8ccd2">-</span>'
            if hh.get('beat'):
                b, n, _ = hh['beat']
                col = '#1e8e3e' if b >= n * 0.75 else ('#e8710a' if b >= n * 0.5 else '#c5221f')
                bm = f'<span style="color:{col};font-weight:700">{b}/{n}</span>'
            h.append('<tr style="border-top:1px solid #f8f9fa">'
                     f'<td style="padding:7px 0;font-size:11.5px;color:#5f6368">'
                     f'{e["d"]:%m/%d}<br><span style="font-size:9px;color:#c8ccd2">{tg}</span></td>'
                     f'<td style="font-size:12px"><b style="color:#111">{e["sym"]}</b>'
                     f'<br><span style="font-size:9.5px;color:#9aa0a6">{cn_name(e["sym"], e["name"])}'
                     f' · {cn_period(e.get("period",""))}'
                     + ('<span style="color:#b06000"> · 预计</span>' if e.get('estimated') else '')
                     + '</span></td>'
                     f'<td style="text-align:right;font-size:11.5px">{mtext}</td>'
                     f'<td style="text-align:right;font-size:11.5px">{ptext}</td>'
                     f'<td style="text-align:right;font-size:11.5px">{bm}</td></tr>')
            shown += 1
        h.append('</table></div>')

    # 口径说明
    h.append('<div style="background:#eef2f7;border-radius:10px;padding:9px 11px;margin-top:12px;'
             'font-size:10.5px;color:#6b7280;line-height:1.7">'
             '<b>口径说明</b><br>'
             '· <b>净利率</b> = 上一季度实际净利率，副标为去年同期同季<br>'
             '· <b>预期市盈率</b> = 当前价格 ÷ 下个财年 EPS 一致预期<br>'
             '· <b>上季营收</b> = 最新已公布季度，副标为环比<br>'
             '· <b>财报前后1日</b> = 财报日前一交易日收盘 → 后一交易日收盘<br>'
             '· <b>前后3日</b> = 前三交易日收盘 → 后三交易日收盘<br>'
             '· <b>平时日均</b> = 近 100 个交易日的平均绝对日涨跌幅<br>'
             '· 部分外国公司（如台积电 ADR）无财务比率数据，显示为「-」</div>')

    h.append('<div style="background:#eef2f7;border-radius:10px;padding:9px 11px;margin-top:8px;'
             'font-size:10.5px;color:#6b7280;line-height:1.7">'
             'ℹ️ <b>OPENAI / ANTHROPIC</b> 是私有公司，没有公开财报日历<br>'
             '可盯相关标的：<b>MSFT</b>（OpenAI 大股东）· <b>AMZN / GOOGL</b>（Anthropic 投资方）</div>')

    h.append(f'<div style="font-size:10.5px;color:#b0b5bd;margin-top:12px;line-height:1.7">'
             f'数据 Nasdaq · {datetime.now():%H:%M} · 仅供参考</div>')
    h.append('</div>')
    return ''.join(h)
