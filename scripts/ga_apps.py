"""ดึงยอดเข้าใช้รายแอปของพอร์ทัล TTM จาก Google Analytics 4 แล้วเขียนเป็น visits.json
ให้หน้า 27-PortalPulse.html อ่านไปแสดง (ทำงานผ่าน .github/workflows/ga-apps.yml วันละครั้ง)

- เชื่อม GA4 แบบไม่ใช้คีย์ผ่าน Workload Identity Federation (Variables GCP_WIF_PROVIDER, GCP_SA_EMAIL)
  หรือแบบเดิมด้วยคีย์ใน GitHub Secret ชื่อ GA_SA_KEY (ห้ามใส่คีย์ในไฟล์ใดๆ ใน repo)
- Property ID อ่านจาก GitHub Variable ชื่อ GA_PROPERTY_ID (ถ้าไม่ตั้ง ใช้ค่าเดิมที่ ga_stats.py ใช้)
- นับเฉพาะหน้าที่เป็นการ์ดสาธารณะในพอร์ทัล (ไม่รวมการ์ด data-private) หน้าอื่นรวมเป็น "หน้าอื่นๆ"
โดย ภก.จีรภัทร พลายงาม สสจ.สมุทรปราการ
"""
import os, re, json, html, datetime, urllib.parse
from zoneinfo import ZoneInfo
from collections import defaultdict
from google.oauth2 import service_account
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import (RunReportRequest, DateRange, Metric, Dimension,
    FilterExpression, FilterExpressionList, Filter, OrderBy)

PROP = (os.environ.get('GA_PROPERTY_ID') or '557339187').strip()
BASE = '/my-html-app/'
SCOPES = ['https://www.googleapis.com/auth/analytics.readonly']
if os.environ.get('GA_SA_KEY'):   # แบบเดิม: คีย์ JSON ใน GitHub Secret
    creds = service_account.Credentials.from_service_account_info(json.loads(os.environ['GA_SA_KEY']), scopes=SCOPES)
else:                             # แบบไม่ใช้คีย์: Workload Identity Federation (google-github-actions/auth)
    import google.auth
    creds, _ = google.auth.default(scopes=SCOPES)
client = BetaAnalyticsDataClient(credentials=creds)
notes = []

# ---------- 1) อ่านรายชื่อแอปจากการ์ดใน index.html ----------
src = open('index.html', encoding='utf-8').read()
cats, pos = {}, []
for m in re.finditer(r'<section class="cat[^"]*" id="(cat-[\w-]+)"', src):
    h = re.search(r'<h2>(.*?)</h2>', src[m.end():m.end() + 3000], re.S)
    name = re.sub(r'<[^>]+>', '', h.group(1)).strip() if h else m.group(1)
    cats[m.group(1)] = html.unescape(re.sub(r'\s+', ' ', name))
    pos.append((m.start(), m.group(1)))

def cat_at(i):
    c = None
    for p, cid in pos:
        if p <= i: c = cid
    return c

apps, private = {}, set()
for m in re.finditer(r'<a\s+([^>]*class="card[^"]*"[^>]*)>(.*?)</a>', src, re.S):
    attrs, inner = m.group(1), m.group(2)
    href = re.search(r'href="([^"]+)"', attrs)
    if not href: continue
    href = urllib.parse.unquote(html.unescape(href.group(1)).split('#')[0].split('?')[0])
    if re.match(r'^(https?:)?//', href) or not href or href.startswith(('mailto:', 'javascript:')): continue
    path = BASE + href.lstrip('./')
    if path.endswith('/'): path += 'index.html'
    if 'data-private' in attrs:
        private.add(path); continue
    t = re.search(r'<span class="card-title">(.*?)(<span class="tag|</span>)', inner, re.S)
    dn = re.search(r'data-name="([^"]*)"', attrs)
    name = re.sub(r'<[^>]+>', '', t.group(1)).strip() if t else (dn.group(1) if dn else href)
    dc = re.search(r'data-cat="([^"]+)"', attrs)
    cid = dc.group(1) if dc else (cat_at(m.start()) or 'other')
    apps.setdefault(path, {'path': path, 'file': href, 'name': html.unescape(re.sub(r'\s+', ' ', name))[:90],
                           'cat': cid})
PORTAL = {BASE, BASE + 'index.html'}
print(len(apps), 'apps in portal,', len(private), 'private skipped')

def norm(p):
    p = (p or '').split('?')[0].split('#')[0]
    p = urllib.parse.unquote(p)
    return p

def key_of(p):
    p = norm(p)
    if p in PORTAL: return 'portal'
    if p in apps: return p
    if p.endswith('/') and p + 'index.html' in apps: return p + 'index.html'
    return None  # หน้าอื่น/หน้าส่วนตัว -> ไม่แยกรายชื่อ

# ---------- 2) ตัวช่วยเรียก GA4 Data API ----------
PAGE_FILTER = FilterExpression(filter=Filter(field_name='pagePath',
    string_filter=Filter.StringFilter(match_type=Filter.StringFilter.MatchType.BEGINS_WITH, value=BASE)))

def run(dims, mets, start, end=None, filt=PAGE_FILTER, limit=100000, order=None):
    req = RunReportRequest(property=f'properties/{PROP}', date_ranges=[DateRange(start_date=start, end_date=end or days[-1])],
        dimensions=[Dimension(name=d) for d in dims], metrics=[Metric(name=x) for x in mets], limit=limit)
    if filt is not None: req.dimension_filter = filt
    if order: req.order_bys = order
    out = []
    for r in client.run_report(req).rows:
        out.append([d.value for d in r.dimension_values] + [float(v.value) for v in r.metric_values])
    return out

def try_run(label, *a, **k):
    try: return run(*a, **k)
    except Exception as e:
        notes.append(f'{label}: {type(e).__name__}: {str(e)[:160]}'); print('WARN', label, e); return []

# วันที่ตามเวลาไทย (GA4 ของพอร์ทัลตั้งเขตเวลาไทย) นับถึงเมื่อวาน ข้อมูลวันนี้ยังไม่ครบ
today = datetime.datetime.now(ZoneInfo('Asia/Bangkok')).date()
yday = today - datetime.timedelta(days=1)
days = [(yday - datetime.timedelta(days=i)).isoformat() for i in range(89, -1, -1)]
didx = {d: i for i, d in enumerate(days)}
gdate = lambda s: f'{s[:4]}-{s[4:6]}-{s[6:]}'

# ภาพรวมทั้งเว็บ (ช่วง 7/30/90 วัน) — ผู้ใช้ไม่บวกข้ามวันได้ จึงดึงแยกแต่ละช่วง
totals = {}
for n in (7, 30, 90):
    r = run([], ['activeUsers', 'newUsers', 'sessions', 'screenPageViews', 'averageSessionDuration', 'engagementRate'], days[-n])
    v = r[0] if r else [0] * 6
    totals[f'd{n}'] = {'users': int(v[0]), 'newUsers': int(v[1]), 'sessions': int(v[2]), 'views': int(v[3]),
                       'avgSec': round(v[4], 1), 'engRate': round(v[5], 4)}

# รายวัน 90 วัน
daily = {d: {'d': d, 'users': 0, 'sessions': 0, 'views': 0} for d in days}
for d, u, s, v in run(['date'], ['activeUsers', 'sessions', 'screenPageViews'], days[0]):
    d = gdate(d)
    if d in daily: daily[d].update(users=int(u), sessions=int(s), views=int(v))

# รายแอป รายวัน (ยอดเปิดดู) 90 วัน
series = defaultdict(lambda: [0] * 90)
other = {'views7': 0, 'views30': 0, 'views90': 0}
for d, p, v in run(['date', 'pagePath'], ['screenPageViews'], days[0]):
    d = gdate(d); k = key_of(p)
    if d not in didx: continue
    i = didx[d]
    if k is None:
        other['views90'] += int(v)
        if i >= 60: other['views30'] += int(v)
        if i >= 83: other['views7'] += int(v)
        continue
    series[k][i] += int(v)

# ผู้ใช้รายแอป (ช่วง 7/30/90)
users = defaultdict(dict)
for n in (7, 30, 90):
    for p, u, s in run(['pagePath'], ['activeUsers', 'sessions'], days[-n]):
        k = key_of(p)
        if k: users[k][f'users{n}'] = users[k].get(f'users{n}', 0) + int(u)

# เหตุการณ์ app_open (ตามหน้าแอป) และ app_click (กดจากพอร์ทัล ต้องมี custom dimension app_path)
opens = defaultdict(int)
ev_filter = FilterExpression(and_group=FilterExpressionList(expressions=[PAGE_FILTER,
    FilterExpression(filter=Filter(field_name='eventName', string_filter=Filter.StringFilter(value='app_open')))]))
for p, c in try_run('app_open', ['pagePath'], ['eventCount'], days[-30], filt=ev_filter):
    k = key_of(p)
    if k: opens[k] += int(c)
clicks = defaultdict(int); click_src = defaultdict(int)
ck_filter = FilterExpression(filter=Filter(field_name='eventName', string_filter=Filter.StringFilter(value='app_click')))
for ap, c in try_run('app_click (ต้องลงทะเบียน custom dimension app_path ใน GA4)', ['customEvent:app_path'], ['eventCount'], days[-30], filt=ck_filter):
    k = key_of(ap)
    if k: clicks[k] += int(c)
for s, c in try_run('click_source (ต้องลงทะเบียน custom dimension click_source ใน GA4)', ['customEvent:click_source'], ['eventCount'], days[-30], filt=ck_filter):
    click_src[s] += int(c)

# อุปกรณ์ ช่องทาง เมือง ชั่วโมง×วัน (30 วัน)
devices = [{'k': d, 'users': int(u)} for d, u in run(['deviceCategory'], ['activeUsers'], days[-30])]
channels = [{'k': c, 'sessions': int(s)} for c, s in run(['sessionDefaultChannelGroup'], ['sessions'], days[-30])]
cities = sorted([{'k': c, 'users': int(u)} for c, u in run(['city'], ['activeUsers'], days[-30]) if c and c != '(not set)'],
                key=lambda x: -x['users'])[:12]
heat = [[0] * 24 for _ in range(7)]
for wd, hr, v in run(['dayOfWeek', 'hour'], ['screenPageViews'], days[-30]):
    heat[int(wd)][int(hr)] += int(v)

# ---------- 2a) แยกคนใหม่ / คนเดิม (newVsReturning) ----------
NV = {'new': 'new', 'returning': 'ret'}
nvr = {'totals': {}, 'daily': {d: {'new': [0, 0, 0], 'ret': [0, 0, 0]} for d in days}, 'apps': defaultdict(dict)}
for n in (7, 30, 90):
    t = {'new': None, 'ret': None}
    for g, u, se, v, av, er in try_run(f'nvr totals d{n}', ['newVsReturning'], ['activeUsers', 'sessions', 'screenPageViews', 'averageSessionDuration', 'engagementRate'], days[-n]):
        if g in NV: t[NV[g]] = {'users': int(u), 'sessions': int(se), 'views': int(v), 'avgSec': round(av, 1), 'engRate': round(er, 4)}
    nvr['totals'][f'd{n}'] = t
for d, g, u, se, v in try_run('nvr daily', ['date', 'newVsReturning'], ['activeUsers', 'sessions', 'screenPageViews'], days[0]):
    d = gdate(d)
    if d in nvr['daily'] and g in NV: nvr['daily'][d][NV[g]] = [int(u), int(se), int(v)]
nvr['daily'] = [[d, nvr['daily'][d]['new'], nvr['daily'][d]['ret']] for d in days]
for lab, start, end in (('7', days[-7], None), ('30', days[-30], None), ('90', days[0], None), ('p30', days[-60], days[-31])):
    for p, g, v, u in try_run(f'nvr apps {lab}', ['pagePath', 'newVsReturning'], ['screenPageViews', 'activeUsers'], start, end):
        k = key_of(p)
        if not k or g not in NV: continue
        a = nvr['apps'][k].setdefault(NV[g], {})
        a['v' + lab] = a.get('v' + lab, 0) + int(v)
        if lab != 'p30': a['u' + lab] = a.get('u' + lab, 0) + int(u)
nvr['apps'] = dict(nvr['apps'])

# ---------- 2c) สรุปรายเดือน (ย้อนหลัง 6 เดือน) และแอปที่ดันยอดแต่ละวัน ----------
m0 = yday.replace(day=1)
for _ in range(5): m0 = (m0 - datetime.timedelta(days=1)).replace(day=1)
mstart = m0.isoformat()
monthly = {}
for ym, u, nu, se, v, av in try_run('monthly totals', ['yearMonth'], ['activeUsers', 'newUsers', 'sessions', 'screenPageViews', 'averageSessionDuration'], mstart):
    monthly[ym] = {'users': int(u), 'newUsers': int(nu), 'sessions': int(se), 'views': int(v), 'avgSec': round(av, 1), 'apps': {}, 'prov': {}}
for ym, p, v, u in try_run('monthly apps', ['yearMonth', 'pagePath'], ['screenPageViews', 'activeUsers'], mstart):
    k = key_of(p)
    if ym in monthly and k:
        a = monthly[ym]['apps'].setdefault(k, [0, 0]); a[0] += int(v); a[1] += int(u)
for ym, c, r, u, v in try_run('monthly geo', ['yearMonth', 'country', 'region'], ['activeUsers', 'screenPageViews'], mstart):
    if ym in monthly:
        monthly[ym]['prov'][c + '|' + r] = [int(u), int(v)]
for ym, m in monthly.items():
    m['apps'] = sorted([[k, v[0], v[1]] for k, v in m['apps'].items()], key=lambda x: -x[1])[:20]
    m['prov'] = sorted([[k, v[0], v[1]] for k, v in m['prov'].items()], key=lambda x: -x[1])[:15]
day_top = []
for i in range(90):
    best = max(((k, s[i]) for k, s in series.items() if k != 'portal'), key=lambda x: x[1], default=(None, 0))
    day_top.append([best[0], best[1]] if best[1] > 0 else None)

# ---------- 2b) พื้นที่ที่เข้ามาดู (ประเทศ / จังหวัด / เมือง) + พิกัดจาก OpenStreetMap (เก็บแคชใน geo_cache.json) ----------
geo = {}
for n in (7, 30, 90):
    rows_g = try_run(f'geo d{n}', ['country', 'region', 'city', 'newVsReturning'], ['activeUsers', 'sessions', 'screenPageViews'], days[-n])
    geo[f'd{n}'] = [{'country': c, 'region': r, 'city': ct, 'nv': NV.get(g, ''), 'users': int(u), 'sessions': int(se), 'views': int(v)}
                    for c, r, ct, g, u, se, v in rows_g]

def geocode_all():
    import time, urllib.request
    try: cache = json.load(open('geo_cache.json', encoding='utf-8'))
    except Exception: cache = {}
    want = []
    for r in geo.get('d90', []):
        c, rg, ct = r['country'], r['region'], r['city']
        if not c or c == '(not set)': continue
        want.append((c, '', ''))
        if rg and rg != '(not set)':
            want.append((c, rg, ''))
            if ct and ct != '(not set)': want.append((c, rg, ct))
    done = 0
    for c, rg, ct in dict.fromkeys(want):
        k = '|'.join((c, rg, ct))
        if k in cache or done >= 150: continue
        q = {'format': 'jsonv2', 'limit': '1', 'country': c}
        if rg: q['state'] = rg
        if ct: q['city'] = ct
        url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(q)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'TTM-PortalPulse/1.0 (daily GA4 summary)', 'Accept-Language': 'th,en'})
            res = json.loads(urllib.request.urlopen(req, timeout=20).read().decode('utf-8'))
            cache[k] = [round(float(res[0]['lat']), 4), round(float(res[0]['lon']), 4)] if res else None
        except Exception as e:
            print('geocode fail', k, e); time.sleep(2)
        done += 1; time.sleep(1.2)   # นโยบาย Nominatim: ไม่เกิน 1 ครั้งต่อวินาที
    json.dump(cache, open('geo_cache.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
    return {k: v for k, v in cache.items() if v}
try: places = geocode_all()
except Exception as e: places = {}; notes.append(f'geocode: {type(e).__name__}: {str(e)[:120]}')

# ---------- 3) รวมผล ----------
def pack(k, meta):
    s = series.get(k, [0] * 90)
    u = users.get(k, {})
    return dict(meta, views7=sum(s[83:]), views30=sum(s[60:]), views90=sum(s),
                users7=u.get('users7', 0), users30=u.get('users30', 0), users90=u.get('users90', 0),
                opens30=opens.get(k, 0), clicks30=clicks.get(k, 0),
                prev30=sum(s[30:60]), spark=s[60:])

rows = [pack(k, meta) for k, meta in apps.items()]
rows.sort(key=lambda x: (-x['views30'], -x['views90'], x['name']))
catsum = defaultdict(lambda: {'views30': 0, 'views90': 0, 'apps': 0, 'active': 0})
for r in rows:
    c = catsum[r['cat']]; c['views30'] += r['views30']; c['views90'] += r['views90']; c['apps'] += 1
    c['active'] += 1 if r['views30'] > 0 else 0
out = {
    'generated': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'range': {'start': days[0], 'end': days[-1]},
    'totals': totals,
    'daily': [daily[d] for d in days],
    'portal': pack('portal', {'path': BASE, 'file': 'index.html', 'name': 'หน้าพอร์ทัล (index)', 'cat': 'portal'}),
    'apps': rows,
    'other': other,
    'categories': [dict(id=c, name=cats.get(c, c), **v) for c, v in sorted(catsum.items(), key=lambda x: -x[1]['views30'])],
    'devices': devices, 'channels': channels, 'cities': cities, 'heat': heat,
    'geo': geo, 'places': places, 'nvr': nvr, 'monthly': monthly, 'dayTop': day_top,
    'clickSources': [{'k': k, 'n': v} for k, v in sorted(click_src.items(), key=lambda x: -x[1])],
    'notes': notes,
}
json.dump(out, open('visits.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('wrote visits.json:', len(rows), 'apps,', totals['d30'], 'notes:', notes)
