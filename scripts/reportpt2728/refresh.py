#!/usr/bin/env python3
r"""อัปเดตข้อมูล ReportPT2728.html (CannaTrack) รอบสัปดาห์ แล้วสรุปตัวเลขที่เปลี่ยน

ใช้:
  python3 scripts/reportpt2728/refresh.py \
      --inputs /path/to/private-inputs \   # โฟลเดอร์ไฟล์ทะเบียน (ไม่อยู่ใน repo เพราะมีข้อมูลส่วนบุคคล)
      --responses responses.csv \           # export CSV ล่าสุดของชีต "การตอบแบบฟอร์ม 1"
      [--asof YYYY-MM-DD] [--summary summary.md]

โฟลเดอร์ --inputs ต้องมี:
  licenses.csv (บังคับ), renewals-*.xlsx, exports*.xlsx (ไม่บังคับ) และ labels.json
  {"license_label": "...", "renewals_label": "...", "exports_label": "..."}

สคริปต์เรียก build.py (ตรรกะจับคู่เดียวกับที่สร้างข้อมูลเดิม) แล้วคำนวณสถานะ
ส่ง/ส่งไม่ครบ/ยังไม่ส่ง/ไม่เคยส่ง/ยังไม่ถึงรอบ แบบเดียวกับหน้าเว็บ (statusOf)
เทียบก่อน-หลัง และเขียนสรุปเป็น Markdown (ใช้เป็นเนื้อหา PR ได้)
"""
import argparse, collections, datetime, glob, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(HERE, '..', '..', 'ReportPT2728.html')
REPS = {'2728': ('ภท.27/28', 'S', ('f27', 'f28')), '29': ('ภท.29', 'S', ('f29',)), '31': ('ภท.31', 'E', ('f31',))}
ORDER = [('ok', 'ส่งครบ'), ('part', 'ส่งไม่ครบ'), ('no', 'ยังไม่ส่ง'), ('never', 'ไม่เคยส่งเลย'), ('new', 'ยังไม่ถึงรอบ')]
THM = ['', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']


def load(path):
    h = open(path, encoding='utf-8').read()
    return json.loads(re.search(r'<script id="pt-data" type="application/json">(.*?)</script>', h, re.S).group(1))


def prev_month(k):
    y, m = map(int, k.split('-'))
    return f'{y - (m == 1)}-{12 if m == 1 else m - 1:02d}'


def month_end(k):
    y, m = map(int, k.split('-'))
    nxt = datetime.date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return (nxt - datetime.timedelta(days=1)).isoformat()


def mlabel(k):
    y, m = map(int, k.split('-'))
    return f'{THM[m]} {str(y + 543)[2:]}'


def statuses(D, today):
    """จำลอง statusOf() ของหน้าเว็บ: คืน {rep: {month: Counter}} ของใบที่ยังไม่หมดอายุ"""
    LIC = [dict(no=r[0], exp=r[4], issued=r[5], lt=r[6] or 'S',
                R={k: dict(months=collections.defaultdict(set), first=None) for k in REPS}) for r in D['lic']]

    def add(L, rep, d, files):
        R = L['R'][rep]
        for f in files:
            R['months'][d[:7]].add(f)
        R['months'][d[:7]]                       # เดือนที่ส่ง แม้ไม่มีไฟล์
        if not R['first'] or d < R['first']:
            R['first'] = d
    for s in D['subs']:
        d, p, fl, f27, f28 = s[:5]
        f29 = s[5] if len(s) > 5 else []
        f31 = s[6] if len(s) > 6 else []
        p31 = s[7] if len(s) > 7 else []
        for q in p31:
            add(LIC[q], '31', d, ['f31'] if f31 else [])
        if p < 0:
            continue
        add(LIC[p], '2728', d, [f for f, v in (('f27', f27), ('f28', f28)) if v])
        if f29:
            add(LIC[p], '29', d, ['f29'])
    out = {}
    for rep, (_, lt, files) in REPS.items():
        out[rep] = {}
        rows = [L for L in LIC if L['exp'] >= today and L['lt'] == lt and (rep != '29' or L['R']['29']['first'])]
        for k in (D['_cur'], prev_month(D['_cur'])):
            c = collections.Counter()
            for L in rows:
                R = L['R'][rep]
                due = (not L['issued'] or L['issued'] <= month_end(prev_month(k))) and \
                      (rep != '29' or (R['first'] and R['first'][:7] <= k))
                if k not in R['months']:
                    c['new' if not due else 'no' if R['first'] else 'never'] += 1
                else:
                    c['ok' if len(R['months'][k] & set(files)) == len(files) else 'part'] += 1
            c['all'] = len(rows)
            out[rep][k] = c
    return out


def summary(old, new, today):
    cur = today[:7]
    old['_cur'] = new['_cur'] = cur
    so, sn = statuses(old, today), statuses(new, today)
    ln = []
    ln.append(f"ข้อมูล ณ **{new['asof']}** · ส่งล่าสุด {new['lastSubmission']} (เดิม {old['lastSubmission']})")
    ln.append(f"แถวคำตอบ {len(new['subs']):,} (+{len(new['subs']) - len(old['subs']):,}) · "
              f"ใบอนุญาต active {len(new['lic']):,} (เดิม {len(old['lic']):,}) · "
              f"จับคู่ไม่ได้ {len(new['unmatched']):,} (เดิม {len(old['unmatched']):,})")
    for rep, (name, _, _) in REPS.items():
        ln.append('')
        ln.append(f'**{name}**')
        ln.append('')
        ln.append('| รอบเดือน | ' + ' | '.join(t for _, t in ORDER) + ' | ทั้งหมด |')
        ln.append('|---|' + '---:|' * (len(ORDER) + 1))
        for k in (prev_month(cur), cur):
            a, b = so[rep][k], sn[rep][k]
            cell = lambda key: f'{b[key]:,}' + (f' ({b[key] - a[key]:+,})' if b[key] != a[key] else '')
            ln.append(f'| {mlabel(k)}{" (เดือนนี้ ยังไม่ครบเดือน)" if k == cur else ""} | ' +
                      ' | '.join(cell(key) for key, _ in ORDER) + f' | {cell("all")} |')
    ln.append('')
    ln.append('ตัวเลขในวงเล็บ = เปลี่ยนจากข้อมูลเดิมบน main · นับเฉพาะใบอนุญาตที่ยังไม่หมดอายุ (เหมือนหน้าเว็บค่าเริ่มต้น)')
    return '\n'.join(ln)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inputs', required=True)
    ap.add_argument('--responses', required=True)
    ap.add_argument('--asof', default=datetime.date.today().isoformat())
    ap.add_argument('--summary', default='')
    ap.add_argument('--html', default=HTML)
    a = ap.parse_args()

    lab = {}
    lp = os.path.join(a.inputs, 'labels.json')
    if os.path.exists(lp):
        lab = json.load(open(lp, encoding='utf-8'))
    lic = os.path.join(a.inputs, 'licenses.csv')
    if not os.path.exists(lic):
        raise SystemExit('ไม่พบ ' + lic)
    cmd = [sys.executable, os.path.join(HERE, 'build.py'), '--html', a.html, '--licenses', lic,
           '--responses', a.responses, '--asof', a.asof]
    if lab.get('license_label'):
        cmd += ['--license-label', lab['license_label']]
    for f in sorted(glob.glob(os.path.join(a.inputs, 'renewals*.xlsx'))):
        cmd += ['--renewals', f]
    if lab.get('renewals_label'):
        cmd += ['--renewals-label', lab['renewals_label']]
    for f in sorted(glob.glob(os.path.join(a.inputs, 'exports*.xlsx'))):
        cmd += ['--exports', f]
    if lab.get('exports_label'):
        cmd += ['--exports-label', lab['exports_label']]

    old = load(a.html)
    subprocess.run(cmd, check=True)
    new = load(a.html)
    md = summary(old, new, a.asof)
    if a.summary:
        open(a.summary, 'w', encoding='utf-8').write(md + '\n')
    print(md)


if __name__ == '__main__':
    main()
