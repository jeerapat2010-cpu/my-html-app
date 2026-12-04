#!/usr/bin/env python3
"""สร้างข้อมูลแดชบอร์ด ReportPT2728.html (ภท.27/ภท.28 สมุทรปราการ)

ใช้:
  python3 scripts/reportpt2728/build.py \
      --licenses ใบอนุญาต.csv          # ไฟล์ทะเบียนใบอนุญาต (CSV, TIS-620/CP874 หรือ UTF-8)
      --responses responses.csv        # export CSV ของชีต "การตอบแบบฟอร์ม 1"
      --asof 2026-12-04                # วันที่ของข้อมูล (ค่าเริ่มต้น = วันนี้)

สคริปต์จะเขียนข้อมูลลงใน ReportPT2728.html ระหว่างแท็ก <script id="pt-data">
ข้อมูลที่ฝังมีเฉพาะ เลขใบอนุญาต ชื่อสถานประกอบการ อำเภอ ประเภท วันหมดอายุ
วันที่ส่ง และ id ไฟล์ Google Drive เท่านั้น ไม่ฝังเลขบัตรประชาชน เบอร์โทร อีเมล
หรือชื่อบุคคลผู้ขออนุญาต (repo นี้เป็น public)
"""
import argparse, csv, collections, datetime, difflib, io, json, os, re, sys

THD = str.maketrans('๐๑๒๓๔๕๖๗๘๙', '0123456789')
THM = {'ม.ค.': 1, 'ก.พ.': 2, 'มี.ค.': 3, 'เม.ย.': 4, 'พ.ค.': 5, 'มิ.ย.': 6,
       'ก.ค.': 7, 'ส.ค.': 8, 'ก.ย.': 9, 'ต.ค.': 10, 'พ.ย.': 11, 'ธ.ค.': 12}


def read_csv(path):
    raw = open(path, 'rb').read()
    for enc in ('utf-8-sig', 'cp874'):
        try:
            return list(csv.reader(io.StringIO(raw.decode(enc))))
        except UnicodeDecodeError:
            pass
    raise SystemExit(f'อ่านไฟล์ {path} ไม่ได้')


def thai_date(s):
    p = s.strip().split()
    if len(p) != 3 or p[1] not in THM:
        return None
    return datetime.date(int(p[2]) - 543, THM[p[1]], int(p[0]))


def norm_no(s):
    s = s.translate(THD).replace('o', '0').replace('O', '0')
    return re.sub(r'\s+', '', s)


def keys_of(s):
    """คีย์จับคู่เลขใบอนุญาต: 'ลำดับ/ปี' และเลขระบบออนไลน์ 11xxxxxxxx"""
    s = norm_no(s)
    out = []
    m = re.search(r'(11\d{7,8})', s)
    if m and '/' not in s:
        out.append('ON' + m.group(1))
    m = re.search(r'(\d{1,4})[/\-](25\d\d)$', s) or re.search(r'(\d{1,4})/(25\d\d|6\d)', s)
    if m:
        y = m.group(2)
        y = '25' + y if len(y) == 2 else y
        out.append(f'{int(m.group(1))}/{y}')
        m2 = re.match(r'^[^\d]*3(\d{2,3})/(25\d\d)', s)   # สป3157/2566 -> 157/2566
        if m2:
            out.append(f'{int(m2.group(1))}/{m2.group(2)}')
    return out


def prefix_ok(s):
    """ตัดเลขของจังหวัดอื่น/กรม (นบ-, กรม-, วป-) ออก ไม่ใช้จับคู่ด้วยเลข"""
    s = norm_no(s).lower()
    return bool(re.match(r'^(11\d|สป|sp|สปา|ส\.ป|ส-ป|\d)', s))


def nname(s):
    s = s.translate(THD).lower()
    s = re.sub(r'\(.*?\)', '', s)
    s = re.sub(r'บริษัท|จำกัด|จํากัด|มหาชน|สำนักงานใหญ่|ร้าน|ห้างหุ้นส่วน|หจก\.?|บจก\.?|co\.?,?|ltd\.?|company|limited'
               r'|[\s\.\-_,\'"’​&]', '', s)
    return s


def variants(t):
    t = t.translate(THD)
    out = {nname(t), nname(re.sub(r'[()]', ' ', t))}
    for p in re.findall(r'\((.*?)\)', t):
        out.add(nname(p))
    return {v for v in out if len(v) >= 2}


def sim(a, b):
    best = 0
    for x in variants(a):
        for y in variants(b):
            if len(x) >= 3 and len(y) >= 3 and (x in y or y in x):
                return 1
            best = max(best, difflib.SequenceMatcher(None, x, y).ratio())
    return best


PERSON = re.compile(r'^\s*(นาย|นาง|นางสาว|น\.ส\.|ด\.ช\.|ด\.ญ\.|mr\.?|mrs\.?|ms\.?|miss)\s*\S', re.I)
ADDR = re.compile(r'หมู่|ม\.\s*\d|ต\.|อ\.|ซอย|ซ\.|ถนน|ถ\.|\b1\d{4}\b|moo|road|soi', re.I)


def scrub(t):
    """ข้อความที่ผู้ส่งพิมพ์เอง: ตัดข้อมูลบุคคลออกก่อนฝังใน public repo"""
    t = (t or '').strip()
    if not t:
        return ''
    if PERSON.search(t):
        return '(ชื่อบุคคล – ไม่แสดง)'
    if re.search(r'\d{13}|0\d{8,9}|@', t.replace(' ', '').replace('-', '')):
        return '(มีเลขบัตร/เบอร์โทร – ไม่แสดง)'
    if ADDR.search(t):
        return '(ที่อยู่ – ไม่แสดง)'
    return t[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--licenses', required=True)
    ap.add_argument('--responses', required=True)
    ap.add_argument('--asof', default=datetime.date.today().isoformat())
    ap.add_argument('--html', default=os.path.join(os.path.dirname(__file__), '..', '..', 'ReportPT2728.html'))
    ap.add_argument('--license-label', default='', help='ชื่อที่แสดงของทะเบียนใบอนุญาต เช่น "ใบอนุญาตจำหน่ายกัญชา 25 พ.ย. 69"')
    a = ap.parse_args()

    # ---------- ทะเบียนใบอนุญาต ----------
    L = []
    seen = set()
    for x in read_csv(a.licenses)[1:]:
        if len(x) < 22 or not x[2].strip() or x[0].strip() == 'ลำดับที่':
            continue
        k = norm_no(x[2])
        if k in seen:            # ไฟล์มีตารางท้ายซ้ำ (ออกตามกฎกระทรวงฉบับที่ 2)
            continue
        seen.add(k)
        L.append(dict(no=x[2].strip(), req=x[1].strip(), shop=x[6].strip(), district=x[12].strip(),
                      issued=thai_date(x[17]), exp=thai_date(x[18]), kind=x[20].strip(),
                      st=x[21].strip(), owner=x[3].strip()))

    byk = collections.defaultdict(dict)
    byn = collections.defaultdict(dict)
    for i, l in enumerate(L):
        for s in (l['no'], l['req']):
            for k in keys_of(s):
                byk[k][i] = l
        for v in variants(l['shop']):
            byn[v][i] = l
        if re.search('บริษัท|จำกัด|ห้างหุ้นส่วน', l['owner']):
            byn[nname(l['owner'])][i] = l

    def exactname(t):
        c = {}
        for v in variants(t):
            if len(v) >= 3 and v in byn:
                c.update(byn[v])
        return c

    def namematch(t):
        n = nname(t)
        if len(n) < 3:
            return {}
        if n in byn:
            return byn[n]
        c = {}
        for k, v in byn.items():
            if len(k) >= 5 and len(n) >= 5 and (k in n or n in k):
                c.update(v)
        return c if len(c) == 1 else {}

    # ---------- คำตอบแบบฟอร์ม ----------
    rows = read_csv(a.responses)
    head = rows[0]
    rows = [r for r in rows[1:] if r and re.match(r'\d+/\d+/\d{4}', r[0].strip())]

    def col(pat):
        for i, h in enumerate(head):
            if re.search(pat, h):
                return i
        raise SystemExit('ไม่พบคอลัมน์ ' + pat)
    C_LIC, C_SHOP, C_DIST = col('เลขที่ใบอนุญาต'), col('ชื่อสถานที่จำหน่าย'), col('สถานที่ตั้ง')
    C27, C28, C_NAME = col(r'ภท\. 27'), col(r'ภท\. 28'), col('ชื่อและนามสกุล')

    def pts(s):
        m = re.match(r'(\d+)/(\d+)/(\d{4}),?\s*(\d+):(\d+)', s.strip())
        return datetime.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(m.group(4)), int(m.group(5)))

    ids = lambda cell: list(dict.fromkeys(re.findall(r'id=([\w-]+)', cell)))
    subs = []
    stat = collections.Counter()
    for x in rows:
        raw, shop, comp = x[C_LIC].strip(), x[C_SHOP].strip(), x[C_NAME].strip()
        t = pts(x[0])
        cand, how = {}, ''
        if prefix_ok(raw):
            for k in keys_of(raw):
                if k in byk:
                    cand, how = byk[k], 'num'
                    break
        is_co = bool(re.search('บริษัท|จำกัด', comp))
        nm = namematch(shop) or (namematch(comp) if is_co else {})
        if how == 'num' and len(cand) == 1:
            i, l = next(iter(cand.items()))
            sc = max(sim(shop, l['shop']), sim(comp, l['owner']) if is_co else 0)
            ex = exactname(shop)
            if sc < 0.6 and len(ex) == 1 and next(iter(ex)) not in cand and sc < 0.4:
                cand, how = ex, 'name*'      # เลขพิมพ์ผิด แต่ชื่อร้านตรงกับใบอนุญาตอื่นทุกตัวอักษร
            elif sc < 0.6:
                how = 'num?'                 # ใช้เลขใบอนุญาต แต่ชื่อร้านที่พิมพ์ไม่ตรง
        if not cand and nm:
            cand, how = nm, 'name'
        if len(cand) > 1:
            d0 = t.date()
            c2 = {i: l for i, l in cand.items() if l['st'] == 'active' and l['issued'] and l['issued'] <= d0 + datetime.timedelta(days=60)}
            if len(c2) > 1:
                c2 = {i: l for i, l in c2.items() if l['exp'] and l['exp'] >= d0}
            if len(c2) == 1:
                cand, how = c2, how or 'name'
        li = next(iter(cand)) if len(cand) == 1 else -1
        stat[how if li >= 0 else ('none' if not cand else 'multi')] += 1
        subs.append(dict(t=t, li=li, how=how, raw=raw, shop=shop, f27=ids(x[C27]), f28=ids(x[C28])))

    # ---------- เลือกใบอนุญาตที่สถานะ active ----------
    act = [i for i, l in enumerate(L) if l['st'] == 'active' and l['exp']]
    act.sort(key=lambda i: (L[i]['exp'], L[i]['district'], L[i]['shop']))
    pos = {i: p for p, i in enumerate(act)}
    # ใบอนุญาตเดิมของร้านเดียวกัน (ชื่อสถานประกอบการตรงกันทุกตัวอักษร) -> นับเป็นของใบปัจจุบัน
    fam = {}
    for i, l in enumerate(L):
        if i in pos:
            continue
        same = [j for j in act if nname(L[j]['shop']) and nname(L[j]['shop']) == nname(l['shop'])]
        if len(same) == 1:
            fam[i] = same[0]

    FL = {'num': 0, 'name': 1, 'num?': 2, 'name*': 3}
    out_s, unmatched, mism = [], [], collections.OrderedDict()
    for s in sorted(subs, key=lambda s: s['t']):
        li, fl = s['li'], FL.get(s['how'], 0)
        if li >= 0 and li not in pos and li in fam:
            li, fl = fam[li], 4
        p = pos.get(li, -1) if li >= 0 else -2
        out_s.append([s['t'].strftime('%Y-%m-%d'), p, fl, s['f27'], s['f28']])
        if li < 0:
            unmatched.append([s['t'].strftime('%Y-%m-%d'), scrub(s['raw']), scrub(s['shop'])])
        elif s['how'] in ('num?', 'name*'):
            k = (scrub(s['raw']), scrub(s['shop']), L[s['li']]['no'])
            m = mism.setdefault(k, [k[0], k[1], L[s['li']]['no'], L[s['li']]['shop'], s['how'], 0, ''])
            m[5] += 1
            m[6] = s['t'].strftime('%Y-%m-%d')

    lic = []
    for i in act:
        l = L[i]
        lic.append([l['no'], l['shop'] if l['shop'] not in ('', '-') else '(ไม่ระบุชื่อสถานประกอบการ)',
                    l['district'], l['kind'], l['exp'].isoformat(), l['issued'].isoformat() if l['issued'] else ''])

    data = dict(
        asof=a.asof,
        lastSubmission=max(s['t'] for s in subs).strftime('%Y-%m-%d %H:%M'),
        licenseLabel=a.license_label or os.path.basename(a.licenses),
        lic=lic, subs=out_s, unmatched=unmatched[::-1],
        mismatch=sorted(mism.values(), key=lambda m: -m[5]),
        stats=dict(rows=len(subs), **stat),
    )
    js = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = open(a.html, encoding='utf-8').read()
    html, n = re.subn(r'(<script id="pt-data" type="application/json">).*?(</script>)',
                      lambda m: m.group(1) + js + m.group(2), html, flags=re.S)
    if n != 1:
        raise SystemExit('ไม่พบแท็ก <script id="pt-data"> ใน ' + a.html)
    open(a.html, 'w', encoding='utf-8').write(html)
    print('licenses(active):', len(lic), 'submissions:', len(subs), dict(stat), file=sys.stderr)


if __name__ == '__main__':
    main()
