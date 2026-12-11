#!/usr/bin/env python3
"""สร้างข้อมูลแดชบอร์ด ReportPT2728.html (ภท.27/ภท.28 สมุทรปราการ)

ใช้:
  python3 scripts/reportpt2728/build.py \
      --licenses ใบอนุญาต.csv          # ไฟล์ทะเบียนใบอนุญาต (CSV, TIS-620/CP874 หรือ UTF-8)
      --responses responses.csv        # export CSV ของชีต "การตอบแบบฟอร์ม 1"
      --asof 2026-12-04                # วันที่ของข้อมูล (ค่าเริ่มต้น = วันนี้)
      --renewals 5.1_ต่ออายุ.xlsx --renewals 5.2_ต่ออายุ.xlsx   # (ไม่บังคับ) ไฟล์ต่ออายุใบอนุญาต
      --exports 2.พิจารณาใบอนุญาตส่งออก.xlsx   # (ไม่บังคับ) ทะเบียนใบอนุญาตส่งออก (ชีต สสจ.สป + ออนไลน์)

ทะเบียนใบอนุญาตส่งออก: ใช้คอลัมน์ "สถานะ" 1 = active, 2 = ไม่ต่ออายุ, 0 = ยกเลิก และ
"สถานะร้าน/ฟาร์ม" เป็นประเภทสถานที่ · แถวที่ไม่มีชื่อสถานประกอบการ (เลขที่สำรองไว้) ข้ามไป

แบบรายงานที่ติดตาม (คอลัมน์ในชีตคำตอบเดียวกัน):
  ภท.27/28 = ใบจำหน่าย/แปรรูป ทุกใบ ส่งทุกเดือน
  ภท.29    = ใบจำหน่าย/แปรรูป ที่นำช่อดอกไปแปรรูปเป็นผลิตภัณฑ์ (ร้านที่เคยส่ง ภท.29 อย่างน้อย 1 ครั้ง)
  ภท.31    = ใบอนุญาตส่งออก ส่งทุกเดือน · ผู้ส่งมักกรอกเลขใบจำหน่าย จึงจับคู่กับใบส่งออกด้วยชื่อบริษัท

ไฟล์ต่ออายุ (.xlsx ทุกชีต) ใช้ปรับวันหมดอายุของใบอนุญาตในทะเบียน โดยจับคู่ด้วย
เลขใบอนุญาต (แยกประเภท: สป-3 = จำหน่าย/แปรรูป, สป-2 = ส่งออก) ก่อน แล้วจึงใช้ชื่อสถานประกอบการ
ใบอนุญาตที่ไม่อยู่ในทะเบียน (เช่น เลข กรม-3-xxx หรือใบอนุญาตส่งออก) จะเพิ่มเข้าไปใหม่
ผลการจับคู่ทั้งหมดแสดงในหัวข้อ "คุณภาพข้อมูล" ของหน้าเว็บ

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


LT_SALE, LT_EXPORT = 'S', 'E'      # ประเภทใบอนุญาต: จำหน่าย/แปรรูป, ส่งออก


def lic_type(s):
    """ประเภทจากเลขใบอนุญาต สป-2-x = ส่งออก, สป-3-x = จำหน่าย/แปรรูป, อื่นๆ = None"""
    m = re.match(r'^\D*?[-.\s]*0?([23])[-\s]', norm_no(s) + ' ')
    return {'2': LT_EXPORT, '3': LT_SALE}.get(m.group(1)) if m else None


def canon(s):
    """เลขใบอนุญาตแบบมาตรฐาน: สป-03-16/2565 -> สป-3-16/2565"""
    s = norm_no(s).lower().replace('.', '')
    m = re.match(r'^(\D+?)-?0*(\d+)-0*(\d+)/(25\d\d)$', s)
    return f'{m.group(1)}-{m.group(2)}-{m.group(3)}/{m.group(4)}' if m else s


def read_renewals(path):
    """อ่านไฟล์ต่ออายุ .xlsx: คืน list ของ dict (no, shop, district, ltype, renewed, exp, sheet)
    อ่านเฉพาะคอลัมน์ที่ไม่ใช่ข้อมูลบุคคล"""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        head = [str(h or '').strip() for h in rows[0]]

        def ci(*pats):
            for p in pats:
                for i, h in enumerate(head):
                    if re.search(p, h):
                        return i
            return None
        c_no, c_shop, c_dist = ci('^ใบอนุญาตเลขที่'), ci('ชื่อสถานประกอบการ'), ci('^อำเภอ')
        c_for, c_exp = ci('^ให้เพื่อ'), ci('หมดอายุ')
        c_ren = ci('ต่ออายุวันที่', 'ออกให้')
        if c_no is None or c_exp is None:
            continue
        for r in rows[1:]:
            get = lambda c: str(r[c]).strip() if c is not None and c < len(r) and r[c] is not None else ''
            no = get(c_no)
            if not no:
                continue
            purpose = get(c_for)
            lt = LT_EXPORT if 'ส่งออก' in purpose else LT_SALE if re.search('จำหน่าย|แปรรูป', purpose) else lic_type(no)
            out.append(dict(no=no, shop=get(c_shop), district=get(c_dist), ltype=lt or LT_SALE,
                            renewed=thai_date(get(c_ren)), exp=thai_date(get(c_exp)),
                            sheet=f'{os.path.basename(path)} / {ws.title}'))
    return out


EXP_ST = {'1': 'active', '2': 'ไม่ต่ออายุ', '0': 'ยกเลิก'}


def read_exports(path):
    """ทะเบียนใบอนุญาตส่งออก .xlsx (ทุกชีต) อ่านเฉพาะคอลัมน์ที่ไม่ใช่ข้อมูลบุคคล"""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        head = [str(h or '').strip() for h in rows[0]]

        def ci(*pats):
            for p in pats:
                for i, h in enumerate(head):
                    if re.search(p, h):
                        return i
            return None
        c_no, c_shop, c_dist = ci('^ใบอนุญาตเลขที่'), ci('ชื่อสถานประกอบการ'), ci('^อำเภอ')
        c_iss, c_exp = ci('^ออกให้'), ci('ใบหมดอายุ$')
        c_st, c_kind = ci('^สถานะ$'), ci('^สถานะร้าน')
        if c_no is None or c_shop is None:
            continue
        for r in rows[1:]:
            get = lambda c: str(r[c]).strip() if c is not None and c < len(r) and r[c] is not None else ''
            no, shop = get(c_no), get(c_shop)
            if not no or not shop:
                continue                     # เลขที่สำรองไว้ ยังไม่มีผู้รับอนุญาต
            stc = get(c_st).split('.')[0]
            out.append(dict(no=no, req='', shop=shop if not PERSON.search(shop) else '(ชื่อบุคคล – ไม่แสดง)',
                            district=get(c_dist), issued=thai_date(get(c_iss)), exp=thai_date(get(c_exp)),
                            kind=get(c_kind), st=EXP_ST.get(stc, stc or 'ไม่ระบุ'), owner='',
                            ltype=LT_EXPORT, renewed=None, added=False))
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


DIST_ALIAS = {'บางพลีใหญ่': 'บางพลี', 'เมือง': 'เมืองสมุทรปราการ', 'nofilter': ''}


def norm_dist(t):
    """อำเภอที่ผู้ส่งพิมพ์: ตัด อ./อำเภอ และช่องว่าง แล้วแก้ชื่อที่เป็นตำบล/ชื่อย่อ เช่น บางพลีใหญ่ -> บางพลี"""
    t = re.sub(r'^(อ\.|อำเภอ)\s*', '', (t or '').strip())
    t = re.sub(r'\s+', '', t)
    return DIST_ALIAS.get(t.lower(), t)


def flat(t):
    return re.sub(r'\s+', '', (t or '').translate(THD)).lower()


def read_fixes(path):
    """ตารางแก้เลขใบอนุญาตที่กรอกผิด (fixes.csv): ใช้เมื่อเลขที่กรอก + ชื่อ/อำเภอที่กรอกตรงตามที่ระบุทุกช่อง"""
    if not path or not os.path.exists(path):
        return []
    out = []
    for r in read_csv(path)[1:]:
        r = (r + [''] * 5)[:5]
        if not r[0].strip() or not r[3].strip():
            continue
        out.append(dict(raw=canon(r[0]), name=flat(r[1]), raw0=r[0].strip(), name0=r[1].strip(), dist=norm_dist(r[2]), to=r[3].strip(), why=r[4].strip(), n=0, last=''))
    return out


def load_register(a):
    """ทะเบียนใบอนุญาตจำหน่าย/แปรรูป + ทะเบียนส่งออก + ปรับวันหมดอายุจากไฟล์ต่ออายุ
    คืน (L, renew_log, renew_issue) ใช้ร่วมกันใน main และ register_summary"""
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
                      st=x[21].strip(), owner=x[3].strip(),
                      ltype=lic_type(x[2]) or LT_SALE, renewed=None, added=False))

    # ---------- ทะเบียนใบอนุญาตส่งออก ----------
    exp_n = 0
    for f in a.exports:
        for e in read_exports(f):
            k = (LT_EXPORT, canon(e['no']))
            if any((l['ltype'], canon(l['no'])) == k for l in L):
                continue
            L.append(e)
            exp_n += 1
    if a.exports:
        print('export licences:', exp_n, file=sys.stderr)

    # ---------- ไฟล์ต่ออายุ: ปรับวันหมดอายุ ----------
    renew_log, renew_issue = [], []
    if a.renewals:
        byc = collections.defaultdict(list)
        for i, l in enumerate(L):
            byc[(l['ltype'], canon(l['no']))].append(i)
        hit = {}
        seen_r = {}
        for r in [r for f in a.renewals for r in read_renewals(f)]:
            key = (r['ltype'], canon(r['no']))
            shop = r['shop'] if not PERSON.search(r['shop']) else '(ชื่อบุคคล – ไม่แสดง)'
            if key in seen_r:
                renew_issue.append([r['no'], shop, 'เลขใบอนุญาตซ้ำในไฟล์ต่ออายุ (ใช้แถวแรก)', r['sheet']])
                continue
            seen_r[key] = r
            if not r['exp']:
                renew_issue.append([r['no'], shop, 'ไม่มีวันหมดอายุใหม่ ไม่ได้ปรับ', r['sheet']])
                continue
            cand, how = byc.get(key, []), 'num'
            if len(cand) == 1 and sim(r['shop'], L[cand[0]]['shop']) < 0.6:
                renew_issue.append([r['no'], shop, f'เลขตรงแต่ชื่อในทะเบียนคือ "{L[cand[0]]["shop"]}" ไม่ได้ปรับ', r['sheet']])
                continue
            if not cand:
                cand = [i for i, l in enumerate(L) if l['ltype'] == r['ltype'] and l['st'] == 'active'
                        and nname(l['shop']) == nname(r['shop']) and canon(l['no']).split('/')[-1] == canon(r['no']).split('/')[-1]]
                how = 'name'
            if len(cand) > 1:
                renew_issue.append([r['no'], shop, 'พบในทะเบียนมากกว่า 1 ใบ ไม่ได้ปรับ', r['sheet']])
                continue
            if cand:
                i = cand[0]
                l = L[i]
                if i in hit:
                    renew_issue.append([r['no'], shop, f'ใบอนุญาต {l["no"]} ถูกปรับไปแล้วจากแถวอื่น', r['sheet']])
                    continue
                hit[i] = 1
                old = l['exp']
                if l['st'] != 'active':
                    renew_issue.append([r['no'], shop, f'ทะเบียนระบุสถานะ "{l["st"]}" แต่มีการต่ออายุ ปรับเป็น active', r['sheet']])
                l.update(exp=r['exp'], renewed=r['renewed'] or True, st='active')
                renew_log.append([l['no'], l['shop'], l['ltype'], old.isoformat() if old else '', r['exp'].isoformat(), how])
            else:
                L.append(dict(no=r['no'], req='', shop=shop, district=r['district'], issued=None, exp=r['exp'],
                              kind='', st='active', owner='', ltype=r['ltype'], renewed=r['renewed'] or True, added=True))
                renew_log.append([r['no'], shop, r['ltype'], '', r['exp'].isoformat(), 'add'])
        print('renewals: applied', len(renew_log), 'issues', len(renew_issue), file=sys.stderr)
    return L, renew_log, renew_issue


def register_summary(L):
    """ทะเบียนทุกใบ (รวมหมดอายุ/ไม่ต่ออายุ/ยกเลิก) แบบไม่มีชื่อ/เลขใบ/ข้อมูลบุคคล สำหรับเมนูสรุปจำนวนใบอนุญาต
    แถวละ [ประเภท S/E, อำเภอ, ประเภทสถานที่, วันออก, วันหมดอายุ, สถานะทะเบียน, ต่ออายุ]"""
    out = []
    for l in L:
        rn = l['renewed']
        out.append([l['ltype'], l['district'], l['kind'], l['issued'].isoformat() if l['issued'] else '',
                    l['exp'].isoformat() if l['exp'] else '', l['st'] or 'ไม่ระบุ',
                    (rn.isoformat() if isinstance(rn, datetime.date) else '1') if rn else ''])
    out.sort()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--licenses', required=True)
    ap.add_argument('--responses', required=True)
    ap.add_argument('--asof', default=datetime.date.today().isoformat())
    ap.add_argument('--html', default=os.path.join(os.path.dirname(__file__), '..', '..', 'ReportPT2728.html'))
    ap.add_argument('--license-label', default='', help='ชื่อที่แสดงของทะเบียนใบอนุญาต เช่น "ใบอนุญาตจำหน่ายกัญชา 25 พ.ย. 69"')
    ap.add_argument('--renewals', action='append', default=[], help='ไฟล์ต่ออายุใบอนุญาต .xlsx (ใส่ได้หลายไฟล์)')
    ap.add_argument('--renewals-label', default='', help='ชื่อที่แสดงของไฟล์ต่ออายุ')
    ap.add_argument('--exports', action='append', default=[], help='ทะเบียนใบอนุญาตส่งออก .xlsx')
    ap.add_argument('--exports-label', default='', help='ชื่อที่แสดงของทะเบียนใบอนุญาตส่งออก')
    ap.add_argument('--fixes', default=os.path.join(os.path.dirname(__file__), 'fixes.csv'),
                    help='ตารางแก้เลขใบอนุญาตที่กรอกผิด (ค่าเริ่มต้น fixes.csv ข้างสคริปต์)')
    a = ap.parse_args()

    L, renew_log, renew_issue = load_register(a)

    byk = collections.defaultdict(dict)
    byn = collections.defaultdict(dict)
    for i, l in enumerate(L):
        pre = 'E' if l['ltype'] == LT_EXPORT else ''
        for s in (l['no'], l['req']):
            if l['added'] and not prefix_ok(s):
                continue                 # เลข กรม-3-xxx ไม่ใช้จับคู่ด้วยเลข (ใช้ชื่อแทน)
            for k in keys_of(s):
                byk[pre + k][i] = l
        if pre:
            continue                     # ใบส่งออกของบริษัทเดียวกับใบจำหน่าย: ไม่ใช้ชื่อจับคู่ เพื่อไม่ให้ชนกัน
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
    C29, C31 = col(r'ภท\.\s*29'), col(r'ภท\.\s*31')
    FIX = read_fixes(a.fixes)
    by_canon = collections.defaultdict(list)
    for i, l in enumerate(L):
        by_canon[(l['ltype'], canon(l['no']))].append(i)
    for f in FIX:
        t = by_canon.get((lic_type(f['to']) or LT_SALE, canon(f['to'])), [])
        f['li'] = t[0] if len(t) == 1 else -1
        if f['li'] < 0:
            print('fixes.csv: ไม่พบเลขใบอนุญาต', f['to'], file=sys.stderr)
    dist_fix = collections.Counter()

    # ใบส่งออก: ค้นด้วยชื่อ (ผู้ส่ง ภท.31 มักกรอกเลขใบจำหน่ายของบริษัท)
    EXP = [i for i, l in enumerate(L) if l['ltype'] == LT_EXPORT]

    def exp_by_name(*names):
        c = set()
        for t in names:
            for v in variants(t or ''):
                if len(v) < 3:
                    continue
                for i in EXP:
                    for w in variants(L[i]['shop']):
                        if len(w) >= 3 and (v == w or (min(len(v), len(w)) >= 5 and (v in w or w in v))):
                            c.add(i)
        return c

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
            pre = 'E' if lic_type(raw) == LT_EXPORT else ''
            for k in [pre + k for k in keys_of(raw)]:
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
        skey = how if li >= 0 else ('none' if not cand else 'multi')
        stat[skey] += 1
        # ภท.27/28 และ 29 เป็นของใบจำหน่าย/แปรรูป: ถ้ากรอกเลขใบส่งออก ให้หาใบจำหน่ายของบริษัทเดียวกันด้วยชื่อ
        exp_li = -1
        if li >= 0 and L[li]['ltype'] == LT_EXPORT:
            exp_li = li
            li, how = (next(iter(nm)), 'name') if len(nm) == 1 else (-1, '')
            stat['exp_no'] += 1
        # ตารางแก้เลขที่กรอกผิด (ตรวจทานด้วยคนแล้ว) ใช้แทนผลจับคู่อัตโนมัติ
        dist = norm_dist(x[C_DIST])
        if x[C_DIST].strip() and dist != re.sub(r'^(อ\.|อำเภอ)\s*', '', x[C_DIST].strip()).replace(' ', ''):
            dist_fix[(x[C_DIST].strip(), dist)] += 1
        cr = canon(raw)
        for f in FIX:
            if f['li'] >= 0 and f['raw'] == cr and (not f['name'] or f['name'] in flat(shop) or f['name'] in flat(comp)) \
                    and (not f['dist'] or f['dist'] == dist):
                stat[skey] -= 1
                stat['fix'] += 1
                li, how = f['li'], 'fix'
                f['n'] += 1
                f['last'] = max(f['last'], t.strftime('%Y-%m-%d'))
                break
        f31 = ids(x[C31])
        e31 = []
        if f31:
            c = {exp_li} if exp_li >= 0 else exp_by_name(shop, comp if is_co else '',
                                                          *((L[li]['shop'], L[li]['owner']) if li >= 0 else ()))
            d0 = t.date()
            c2 = {i for i in c if not L[i]['issued'] or L[i]['issued'] <= d0}
            e31 = sorted(c2 or c)
        subs.append(dict(t=t, li=li, how=how, raw=raw, shop=shop, f27=ids(x[C27]), f28=ids(x[C28]),
                         f29=ids(x[C29]), f31=f31, e31=e31, comp=comp if is_co else ''))

    # ---------- เลือกใบอนุญาตที่สถานะ active ----------
    act = [i for i, l in enumerate(L) if l['st'] == 'active' and l['exp']]
    act.sort(key=lambda i: (L[i]['exp'], L[i]['district'], L[i]['shop']))
    pos = {i: p for p, i in enumerate(act)}
    # ใบอนุญาตเดิมของร้านเดียวกัน (ชื่อสถานประกอบการตรงกันทุกตัวอักษร) -> นับเป็นของใบปัจจุบัน
    fam = {}
    for i, l in enumerate(L):
        if i in pos:
            continue
        same = [j for j in act if L[j]['ltype'] == l['ltype'] and nname(L[j]['shop']) and nname(L[j]['shop']) == nname(l['shop'])]
        if len(same) == 1:
            fam[i] = same[0]

    FL = {'num': 0, 'name': 1, 'num?': 2, 'name*': 3, 'fix': 5}
    out_s, unmatched, mism = [], [], collections.OrderedDict()
    un31 = collections.OrderedDict()
    for s in sorted(subs, key=lambda s: s['t']):
        li, fl = s['li'], FL.get(s['how'], 0)
        if li >= 0 and li not in pos and li in fam:
            li, fl = fam[li], 4
        p = pos.get(li, -1) if li >= 0 else -2
        p31 = sorted({pos[i] for i in s['e31'] if i in pos})
        out_s.append([s['t'].strftime('%Y-%m-%d'), p, fl, s['f27'], s['f28'], s['f29'], s['f31'] if p31 else [], p31])
        if s['f31'] and not p31:
            k = scrub(s['shop']) or scrub(s['comp'])
            u = un31.setdefault(k, [k, scrub(s['raw']), 0, '', 'ไม่พบใบส่งออกชื่อนี้' if not s['e31'] else 'ใบส่งออกไม่ active แล้ว'])
            u[2] += 1
            u[3] = s['t'].strftime('%Y-%m-%d')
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
                    l['district'], l['kind'], l['exp'].isoformat(), l['issued'].isoformat() if l['issued'] else '',
                    l['ltype'], (l['renewed'].isoformat() if isinstance(l['renewed'], datetime.date) else '1') if l['renewed'] else ''])

    data = dict(
        asof=a.asof,
        lastSubmission=max(s['t'] for s in subs).strftime('%Y-%m-%d %H:%M'),
        licenseLabel=a.license_label or os.path.basename(a.licenses),
        lic=lic, subs=out_s, unmatched=unmatched[::-1],
        unmatched31=sorted(un31.values(), key=lambda u: u[3], reverse=True),
        exportLabel=a.exports_label or ', '.join(os.path.basename(f) for f in a.exports),
        mismatch=sorted(mism.values(), key=lambda m: -m[5]),
        stats=dict(rows=len(subs), **stat),
        renewLabel=a.renewals_label or ', '.join(os.path.basename(f) for f in a.renewals),
        renewals=renew_log, renewIssues=renew_issue,
        reg=register_summary(L),
        fixes=[[f['raw0'], f['name0'] or ('อำเภอ' + f['dist'] if f['dist'] else ''), f['to'], L[f['li']]['shop'] if f['li'] >= 0 else '', f['why'], f['n'], f['last']] for f in FIX],
        distFix=[[k[0], k[1] or '(ไม่ระบุ)', n] for k, n in dist_fix.items()],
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
