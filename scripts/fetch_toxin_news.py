#!/usr/bin/env python3
"""ดึงหัวข้อข่าวสารพิษปนเปื้อน (หัวข้อ+ลิงก์+แหล่ง+วันที่ เท่านั้น ไม่คัดลอกเนื้อข่าว) จาก Google News RSS
เก็บที่ toxin-news.json ให้ RiverToxin.html อ่าน — ไม่แตะ toxin-events.json (ชุดเหตุการณ์ที่คัดกรองด้วยมือ)"""
import json, os, datetime, urllib.request, urllib.parse, email.utils
import xml.etree.ElementTree as ET
QUERIES = ['สารหนู แม่น้ำ', 'โลหะหนัก แม่น้ำ ตรวจพบ', 'ลักลอบทิ้งกากอุตสาหกรรม', 'กรมควบคุมมลพิษ ผลตรวจน้ำ',
           'ปราจีนบุรี น้ำท่วม สารปนเปื้อน', 'แม่น้ำโขง สารหนู', 'ปรอท ตะกั่ว แคดเมียม ปลา ตรวจ']
OUT = 'toxin-news.json'
old = []
try: old = json.load(open(OUT, encoding='utf-8')).get('items', [])
except Exception: pass
new, errs = [], 0
for q in QUERIES:
    url = 'https://news.google.com/rss/search?q=%s&hl=th&gl=TH&ceid=TH:th' % urllib.parse.quote(q + ' when:30d')
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 RiverToxin-bot'})
        root = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
        for it in root.iter('item'):
            t = (it.findtext('title') or '').strip(); l = (it.findtext('link') or '').strip()
            src = (it.findtext('source') or '').strip()
            try: d = email.utils.parsedate_to_datetime(it.findtext('pubDate')).strftime('%Y-%m-%d')
            except Exception: d = ''
            if src and t.endswith(' - ' + src): t = t[:-len(src) - 3]
            if t and l: new.append({'title': t, 'url': l, 'source': src or 'Google News', 'date': d})
    except Exception as e:
        errs += 1; print('query failed:', q, repr(e)[:100])
if errs == len(QUERIES) and old:
    print('ดึงไม่ได้ทั้งหมด — คงไฟล์เดิม'); raise SystemExit(0)
# ข่าวที่เพิ่มเอง = ลิงก์ตรงของสำนักข่าว (ไม่ใช่ news.google.com) — เก็บไว้ 30 วัน ไม่นับรวมในโควตา 40 ข่าวของบอท
cutoff = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))) - datetime.timedelta(days=30)).strftime('%Y-%m-%d')
manual = [it for it in old if not it['url'].startswith('https://news.google.com/') and it.get('date', '') >= cutoff]
seen = {it['title'][:60] for it in manual}
auto = []
for it in sorted(new, key=lambda x: x['date'], reverse=True) + [i for i in old if i['url'].startswith('https://news.google.com/')]:
    k = it['title'][:60]
    if k in seen: continue
    seen.add(k); auto.append(it)
items = sorted(manual + auto[:40], key=lambda x: x.get('date', ''), reverse=True)
json.dump({'updated': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).isoformat(timespec='seconds'),
           'items': items}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('news items:', len(items))
