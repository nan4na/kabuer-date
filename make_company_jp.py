# EDINETコードリスト（金融庁）から company-jp.json を作り直す。中身が変わったときだけ version を上げる
# 使い方：python3 make_company_jp.py Edinetcode.zip
import csv, io, json, re, sys, zipfile, datetime, unicodedata
# 「株式会社」などを外し、全角英数を半角にする（アプリでの表示・検索用）
def nm(t): return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', t).replace('株式会社', '')).strip()
def kn(t):
    t = re.sub(r'\s+', '', unicodedata.normalize('NFKC', t))
    for w in ('カブシキガイシャ','カブシキカイシャ'): t = t.replace(w, '')
    return t
z = zipfile.ZipFile(sys.argv[1])
name = [n for n in z.namelist() if n.lower().endswith('.csv')][0]
text = z.read(name).decode('cp932')
rows = list(csv.reader(io.StringIO(text)))
head = rows[1]  # 1行目は日付などの説明、2行目が見出し
col = {h: i for i, h in enumerate(head)}
out = {}
for r in rows[2:]:
    if len(r) < len(head) or r[col['上場区分']] != '上場':
        continue
    code = r[col['証券コード']].strip()[:4]
    if not code:
        continue
    out[code] = [code, nm(r[col['提出者名']]), kn(r[col['提出者名（ヨミ）']]), r[col['提出者業種']].strip(), r[col['決算日']].strip()]
new = [out[k] for k in sorted(out)]
old = json.load(open('company-jp.json'))
if old.get('list') == new:
    print('変化なし'); sys.exit(0)
added = len(set(out) - {x[0] for x in old['list']}); removed = len({x[0] for x in old['list']} - set(out))
today = datetime.date.today()
v = today.isoformat()
ver = f"{v}.{int(old['version'].split('.')[-1]) + 1}" if old.get('version', '').startswith(v) else f"{v}.1"
old.update(version=ver, source=f"金融庁 EDINETコードリスト（{today.year}年{today.month}月{today.day}日現在）", list=new)
json.dump(old, open('company-jp.json', 'w'), ensure_ascii=False, separators=(',', ':'))
print(f'更新：{len(new)}社（追加{added}・削除{removed}）version {ver}')
