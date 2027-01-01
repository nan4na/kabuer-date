# EDINET API（金融庁）の書類一覧から、上場会社の開示書類の一覧を作る
#  edinet/list.json   … 直近30日分（1日1回）
#  edinet/today.json  … 直近2日分（1時間ごと）
#  edinet/f-?.xml     … 直近3日分の RSS。アプリを閉じている間の通知用。証券コードの先頭の文字ごとに分ける（各500件まで）
#  edinet/codes.json  … EDINETコード → [証券コード, 会社名]（大量保有報告書の「買われた会社」を調べる）
# キーは環境変数 EDINET_KEY。コードや記録には出さない
import csv, datetime as dt, io, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request, zipfile
KEY = os.environ.get('EDINET_KEY', '').strip()
API = os.environ.get('EDINET_API', 'https://api.edinet-fsa.go.jp/api/v2/documents.json')
ZIP = os.environ.get('EDINET_ZIP', 'https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip')
WAIT = float(os.environ.get('EDINET_WAIT', '2'))
KIND = {'120': '有価証券報告書', '160': '半期報告書', '180': '臨時報告書', '240': '公開買付届出書', '290': '意見表明報告書', '350': '大量保有報告書'}
JST = dt.timezone(dt.timedelta(hours=9)); NOW = dt.datetime.now(JST); TODAY = NOW.date()
nm = lambda t: re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', t or '').replace('株式会社', '')).strip()

def get(url):
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'kabuer-date'}), timeout=60) as r: return r.read()
        except Exception as e:
            # 失敗の文にはURL（キー入り）が混ざることがあるので、種類だけを出す
            print('取得できませんでした:', type(e).__name__, getattr(e, 'code', '')); time.sleep(5 * (n + 1))
    return None
def load(p, d):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d
def dump(p, o):
    s = json.dumps(o, ensure_ascii=False, separators=(',', ':'))
    if os.path.exists(p) and open(p, encoding='utf-8').read() == s: return
    open(p, 'w', encoding='utf-8').write(s)

def codes():
    p = 'edinet/codes.json'; old = load(p, {})
    if old.get('list') and old.get('month') == TODAY.strftime('%Y-%m'): return old['list']
    b = get(ZIP)
    if not b: return old.get('list', {})
    z = zipfile.ZipFile(io.BytesIO(b)); rows = list(csv.reader(io.StringIO(z.read([n for n in z.namelist() if n.lower().endswith('.csv')][0]).decode('cp932'))))
    c = {unicodedata.normalize('NFKC', h): i for i, h in enumerate(rows[1])}
    L = {r[c['EDINETコード']]: [r[c['証券コード']].strip()[:4], nm(r[c['提出者名']])] for r in rows[2:] if len(r) >= len(c) and r[c['上場区分']] == '上場' and r[c['証券コード']].strip()}
    if len(L) < 1000 and not os.environ.get('EDINET_TEST'): return old.get('list', {})
    dump(p, {'month': TODAY.strftime('%Y-%m'), 'list': L}); return L

def day(d, C):
    b = get(API + '?' + urllib.parse.urlencode({'date': d.isoformat(), 'type': 2, 'Subscription-Key': KEY}))
    if b is None: return None
    try: j = json.loads(b)
    except ValueError: return None
    if 'results' not in j:
        print('EDINETの返事:', j.get('statusCode') or j.get('StatusCode') or (j.get('metadata') or {}).get('status')); return None
    out = []
    for r in j['results']:
        k = r.get('docTypeCode'); t = r.get('submitDateTime')
        if k not in KIND or not t or r.get('withdrawalStatus') != '0' or r.get('disclosureStatus', '0') != '0': continue
        name, by = KIND[k], ''
        if k in ('350', '240'):   # 出した人と、買われる会社が別
            x = C.get(r.get('issuerEdinetCode' if k == '350' else 'subjectEdinetCode') or '')
            if not x: continue
            code, co = x; by = nm(r.get('filerName'))
            if k == '350' and '変更' in (r.get('docDescription') or ''): name = '大量保有報告書（変更）'
        else:
            x = C.get(r.get('edinetCode') or ''); s = (r.get('secCode') or '')[:4]
            if not (x or s): continue
            code, co = x or [s, nm(r.get('filerName'))]
        out.append([r['docID'], code, co, name, t[:16], by])
    return out

def rss(rows):   # 会社名を書くと、名前の似た別の会社の☆にも当たるので、コードだけにする（名前はアプリが付ける）
    G = {}
    lim = (TODAY - dt.timedelta(days=3)).isoformat()
    for x in rows:
        if x[4][:10] >= lim: G.setdefault(x[1][0].upper(), []).append(x)
    names = set('123456789') | set(G)
    for g in names:
        it = ''.join(f"<item><guid>{x[0]}</guid><title>({x[1]}) {x[3]}</title></item>" for x in sorted(G.get(g, []), key=lambda x: (x[4], x[0]), reverse=True)[:500])
        s = f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>EDINET</title>{it}</channel></rss>'; p = f'edinet/f-{g}.xml'
        if not os.path.exists(p) or open(p, encoding='utf-8').read() != s: open(p, 'w', encoding='utf-8').write(s)

def main():
    if not KEY: print('EDINET_KEY がまだ入っていません。何もしません'); return
    os.makedirs('edinet', exist_ok=True); C = codes()
    if not C: sys.exit('会社の一覧を取れませんでした')
    L = load('edinet/list.json', {}); T = load('edinet/today.json', {}); have = {}
    for x in (L.get('list') or []) + (T.get('list') or []): have.setdefault(x[4][:10], {})[x[0]] = x
    first = L.get('day') != TODAY.isoformat(); done = set(L.get('days') or [])
    want = [TODAY - dt.timedelta(days=i) for i in range(31)]
    for d in want:
        s = d.isoformat(); n = (TODAY - d).days
        if n > (3 if first else 0) and s in done or not first and n > 0: continue
        r = day(d, C); time.sleep(WAIT)
        if r is None:
            if n == 0: sys.exit('今日の一覧を取れませんでした')
            continue
        have[s] = {x[0]: x for x in r}
        if n: done.add(s)
    lim = want[-1].isoformat(); rows = sorted((x for k, v in have.items() if k >= lim for x in v.values()), key=lambda x: (x[4], x[0]), reverse=True)
    src = '出典：EDINET閲覧（提出）サイト（金融庁）、公共データ利用規約（PDL1.0）をもとに株erが加工して作成'
    if first: dump('edinet/list.json', {'day': TODAY.isoformat(), 'source': src, 'days': sorted(x for x in done if x >= lim), 'list': rows})
    two = (TODAY - dt.timedelta(days=1)).isoformat(); dump('edinet/today.json', {'source': src, 'list': [x for x in rows if x[4][:10] >= two]})
    rss(rows); print(f'{len(rows)}件（今日{len(have.get(TODAY.isoformat(), {}))}件）')
if __name__ == '__main__': main()
