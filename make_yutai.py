# EDINET（金融庁）の有価証券報告書の「株主に対する特典」から、上場会社の株主優待の内容を取り出す
#  edinet/y-?.json      … 証券コードの先頭の文字ごと。{コード: [提出日, 書類の番号, 中身, 配当]}
#                          配当は [決算期の年月, 1株あたりの年間の配当（円）, そのうち中間（円。なければ null）]。書類になければ null
#                          中身は、文（文字列）と表（行の配列）を順に並べたもの。[]＝優待なし、0＝あるが内容は書類に書かれていない、null＝優待の欄がない
#  edinet/y-state.json  … どの日まで調べたか・これから読む書類（途中で止まっても続きから）
# 優待があるかは小さいCSVで見て、ある会社だけ表の形が残るファイルを読む。1件ごとに WAIT 秒あけ、1回に LIMIT 社まで（EDINETに負担をかけない）
import csv, datetime as dt, html, io, json, os, re, sys, time, urllib.parse, zipfile
from html.parser import HTMLParser
import make_edinet as E
LIMIT = int(os.environ.get('YUTAI_LIMIT', '700')); WAIT = float(os.environ.get('EDINET_WAIT', '2.5'))
DOC = 'https://api.edinet-fsa.go.jp/api/v2/documents/'; TAG = 'OverviewOfOperationalProceduresForSharesTextBlock'
NOTE = '出典：EDINET閲覧（提出）サイト（金融庁）、公共データ利用規約（PDL1.0）をもとに株erが抜粋・加工して作成'
HW = {i: i - 0xfee0 for i in range(0xff01, 0xff5f) if chr(i) not in '（）～！？：'}; HW.update({0x3000: 32, 0xa0: 32, 0x200b: None, 0xfeff: None, ord('〜'): ord('～')})
half = lambda t: re.sub(r' +', ' ', (t or '').translate(HW)).strip()
NONE = re.compile(r'(該当事項|該当|特記事項|特に|株主優待(制度|について)?)?(は|が|の)?(特に)?(ありません|ございません|なし|無し|無|ない|該当なし|該当しません|設けておりません|実施しておりません|行っておりません)')
bare = lambda t: re.sub(r'[\s。、\-―ー－—・:：]|[（(]注[）)]?\d*[）)]?', '', t)

BUL = r'[・※①-⑳（(「『●○■□◆◇<【\-]|[\dＡ-Ｚa-zA-Z]{1,2}[.．)）、 ]|注'

class Tree(HTMLParser):   # 表の入れ子だけ分かればよい、小さな読み取り器
    def __init__(s, h): super().__init__(convert_charrefs=True); s.r = {'t': 'root', 'a': {}, 'c': []}; s.s = [s.r]; s.feed(h)
    def handle_starttag(s, t, a):
        if t == 'br': s.s[-1]['c'].append('\n'); return
        if t in ('img', 'col', 'hr', 'meta', 'input'): return
        n = {'t': t, 'a': dict(a), 'c': []}; s.s[-1]['c'].append(n); s.s.append(n)
    def handle_startendtag(s, t, a):
        if t == 'br': s.s[-1]['c'].append('\n')
    def handle_endtag(s, t):
        for i in range(len(s.s) - 1, 0, -1):
            if s.s[i]['t'] == t: del s.s[i:]; return
    def handle_data(s, d): s.s[-1]['c'].append(re.sub(r'[\r\n\t]+', '', d))
def words(n): return n if isinstance(n, str) else ''.join(words(c) for c in n['c'])
def find(n, t):
    for c in n['c']:
        if isinstance(c, dict):
            if c['t'] == t: yield c
            elif t == 'td' or c['t'] != 'table' or t == 'table': yield from find(c, t)
def lines(n, o):
    for c in n['c']:
        if isinstance(c, str): o.append(c)
        else:
            b = c['t'] in ('p', 'div', 'li', 'tr', 'table'); b and o.append('\n'); lines(c, o); b and o.append('\n')
    return o
def cell(td):   # マスの中の改行：箇条書きや数字で始まる行は残し、文の途中の改行はつなぐ
    o = []
    for x in ''.join(lines(td, [])).split('\n'):
        x = re.sub(r'(?<=[^\x00-\x7f]) +| +(?=[^\x00-\x7f])', '', half(x))
        if not x: continue
        if o and not re.match(BUL + r'|\d', x) and not re.search(r'[。:：]$|(円分?|円相当|枚|冊|株|ポイント|%|割引)$', o[-1]): o[-1] += x
        elif o and re.match(r'\d', x) and re.search(r'[はのがをにで、（(～とも以]$', o[-1]): o[-1] += x
        else: o.append(x)
    return '\n'.join(o)
M, H = '\x02', '\x03'   # 縦・横に結合されたセルの続き
def rows(tb):
    out = []; span = {}
    for tr in find(tb, 'tr'):
        r = []; i = 0
        for td in [c for c in tr['c'] if isinstance(c, dict) and c['t'] in ('td', 'th')]:
            while i in span and span[i][0] > 0: r.append(M + span[i][1]); span[i][0] -= 1; i += 1
            v = cell(td)
            for q in range(int(td['a'].get('colspan') or 1)):
                r.append((H if q else '') + v); rs = int(td['a'].get('rowspan') or 1)
                if rs > 1: span[i] = [rs - 1, v]
                i += 1
        while i in span and span[i][0] > 0: r.append(M + span[i][1]); span[i][0] -= 1; i += 1
        if any(x.strip(M + H) for x in r): out.append(r)
    w = max((len(r) for r in out), default=0); out = [r + [''] * (w - len(r)) for r in out]
    sm = lambda r, k: r[k].strip(M + H) == r[k - 1].strip(M + H)
    keep = [k for k in range(w) if any(r[k].strip(M + H) for r in out) and not (k and all(sm(r, k) for r in out))]   # 空の列と、幅だけの列を外す
    return [[r[k] for k in keep] for r in out]
def flow(n, out):   # 文と表を、上から順に並べる
    buf = []
    def cut():
        for p in ''.join(buf).split('\n'):
            p = half(p)
            if p: out.append(p)
        buf.clear()
    def go(n):
        for c in n['c']:
            if isinstance(c, str): buf.append(c)
            elif c['t'] == 'table':
                cut(); R = rows(c); inner = any(True for x in find(c, 'table'))
                if inner or not R or len(R[0]) < 2:
                    for td in find(c, 'td'): flow(td, out)
                elif len(R) == 1 or len(R[0]) == 2 and all(len(r[0].strip(M + H)) <= 3 for r in R): out.extend(' '.join(x for x in r if x and x[0] not in M + H) for r in R)
                else: out.append([list(x) for x in zip(*R)] if len(R[0]) > 4 and len(R) <= 4 and len(R) < len(R[0]) else R)
            elif c['t'] in ('p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5'): cut(); go(c); cut()
            else: go(c)
    go(n); cut()
def after(n, tb, out, st):   # 表の下の注（優待の廃止や変更が、ここに書いてあることがある）
    for c in n['c']:
        if c is tb: st.append(1)
        elif isinstance(c, dict):
            if st: flow({'t': 'div', 'a': {}, 'c': [c]}, out)
            else: after(c, tb, out, st)
        elif st: flow({'t': 'div', 'a': {}, 'c': [c]}, out)
def join(L):   # 行の途中の改行でちぎれた文をつなぐ
    out = []
    for x in L:
        if isinstance(x, str) and out and isinstance(out[-1], str) and len(out[-1]) >= 24 and not re.search(r'[。）)」』:：]$', out[-1]) and not re.match(BUL, x) and not (re.match(r'\d', x) and not re.search(r'[はのがをにで、（(～とも]$', out[-1])): out[-1] += x
        else: out.append(x)
    return out
def blank(R):   # 結合されたセルの続き：見出しと左端は空白、長い文は「〃」、短いものは同じ文字をくり返す
    f = lambda i, k, v: v if v[:1] not in (M, H) else '' if v[0] == H or k == 0 or i < 2 else v[1:] if len(v) < 16 else '〃' if len(v) > 1 else ''
    return [[f(i, k, v) for k, v in enumerate(r)] for i, r in enumerate(R)]
def rights(L):   # 単元未満株の権利・名簿の制限など、優待ではない注意書きを外す
    out = []; skip = False
    for x in L:
        if isinstance(x, str):
            if re.search(r'単元未満株|外国人等|第?189条|会社法第440条|口座管理機関', x) and not re.search(r'贈呈|進呈|優待券|優待品', x): skip = True; continue
            if skip and (re.search(r'権利|請求|定款|会社法|株主名簿に記[載録]することを|取得条項|募集', x) and not re.search(r'優待|贈呈|進呈', x) or len(x) < 4): continue
        skip = False; out.append(x)
    while out and isinstance(out[-1], str) and re.fullmatch(r'[（(]?\s*注?\s*[）)]?\s*[\d.]*\s*', out[-1]): out.pop()
    return [x for x in (re.sub(r'\s*[（(]注[）)]?\s*[\d.]*\s*$', '', x) if isinstance(x, str) else x for x in out) if x]
def pick(h):
    k = h.find(TAG); e = h.find('</ix:nonNumeric>', k) if k >= 0 else -1
    if e < 0: return None
    T = Tree(h[h.find('>', k) + 1:e]).r
    for tb in find(T, 'table'):
        R = [tr for tr in find(tb, 'tr')]
        for i, tr in enumerate(R):
            td = [c for c in tr['c'] if isinstance(c, dict) and c['t'] in ('td', 'th')]
            if len(td) < 2 or '株主に対する特典' not in re.sub(r'\s', '', words(td[0])): continue
            L = []; [flow(c, L) for c in td[1:]]
            for x in R[i + 1:i + int(td[0]['a'].get('rowspan') or 1)]: [flow(c, L) for c in x['c'] if isinstance(c, dict)]
            if sum(len(str(x)) for x in L) < 30 and i + 1 < len(R):   # 見出しだけの行で、中身が下の行に続いている
                B = R[i + 1:]; B = B[:next((j for j, x in enumerate(B) if re.match(r'(事業年度|定時株主総会|基準日|剰余金|[1１]単元|単元未満|公告|株式の名義)', re.sub(r'\s', '', words(x)))), len(B))]; g = []
                for x in B + [None]:
                    q = [c for c in x['c'] if isinstance(c, dict)] if x else []
                    if len([c for c in q if half(words(c))]) > 1: g.append(x); continue
                    if g: flow({'t': 'div', 'a': {}, 'c': [{'t': 'table', 'a': {}, 'c': g}]}, L); g = []
                    for c in q: flow(c, L)
            A = []; after(T, tb, A, []); K = [x for x in rights(A) if isinstance(x, str) and re.search(r'優待|特典|贈呈|進呈', x)]
            if sum(len(str(x)) for x in L) < 30:   # 「（注）２」のように、中身が表の下の注に書いてある
                M = [j for j, x in enumerate(A) if re.search(r'優待|贈呈|進呈', str(x))]; L = L + (A[M[0]:] if M else [])
            else: L = L + K
            return [blank(x) if isinstance(x, list) else x for x in join(rights(L))]
    return None
def small(L):   # 長すぎるものは途中まで
    n = 0; out = []
    for x in L:
        n += len(x) if isinstance(x, str) else sum(len(c) for r in x for c in r)
        if n > 1400 and out: out.append('（続きは書類で見られます）'); break
        out.append(x)
    return out

def get(doc, kind):
    b = E.get(DOC + doc + '?' + urllib.parse.urlencode({'type': kind, 'Subscription-Key': E.KEY})); time.sleep(WAIT)
    try: return zipfile.ZipFile(io.BytesIO(b))
    except Exception: return None
def divs(R):   # 1株あたりの配当。種類株の行をよけるため、当期の行のうち文脈の名前がいちばん短いものを使う
    def one(k):
        L = sorted((r for r in R if r[0].endswith(':' + k) and r[2].startswith('CurrentYear')), key=lambda r: len(r[2]))
        for r in L:
            x = re.sub(r'[,円 ]', '', half(r[-1]))
            if re.fullmatch(r'\d+(\.\d+)?', x): return float(x)
            if x in ('－', '-', '―', '—', 'ー'): return 0.0 if k[0] == 'D' else None
        return None
    e = next((r[-1][:7] for r in R if r[0].endswith(':CurrentPeriodEndDateDEI')), ''); a = one('DividendPaidPerShareSummaryOfBusinessResults')
    if a is None or not re.fullmatch(r'\d{4}-\d{2}', e): return None
    m = one('InterimDividendPaidPerShareSummaryOfBusinessResults'); m = m if m is not None and m <= a else None
    f = lambda x: int(x) if x is not None and x == int(x) else x
    return [e, f(a), f(m)]
# 上場している市場と公式サイト（銘柄の一覧で使う）
#  edinet/co.json … {コード: [市場, 公式サイト]}。市場は p＝東証プライム s＝東証スタンダード g＝東証グロース n＝名古屋 f＝福岡 h＝札幌（東証に上場していない会社だけ）。分からなければ null
OUTER = re.compile(r'pronexus|koukoku|kokoku|e-kanpo|kanpou|edinet|jpx\.co|tse\.or|yutai|nikkei\.|takara-print|tdnet|youtube|twitter|facebook|://x\.com|google|\.go\.jp|\.or\.jp|\.gov')
URL = re.compile(r'(https?)://([A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9\-]+)+)')
def market(R):
    tx = lambda k: ' '.join(re.sub(r'\s', '', half(r[-1])) for r in R if k in r[0])
    for t in (tx('AssociationToWhichSecuritiesAreRegistered'), tx('IssuedSharesTotalNumberOfSharesEtc')):
        for k, m in (('プライム', 'p'), ('スタンダード', 's'), ('グロース', 'g')):
            if k in t and '東京' in t: return m
        for k, m in (('名古屋', 'n'), ('福岡', 'f'), ('札幌', 'h')):
            if k + '証券取引所' in t and '東京証券取引所' not in t: return m
    return None
def site(R):
    hit = lambda x: next((m for m in URL.finditer(x) if not OUTER.search(m[0].lower())), None)
    top = lambda m: (m[1] + '://' + re.sub(r'(\.(?:jp|com|net|biz|info|tokyo|group|co|inc|holdings|global|io|ai))[A-Za-z]*$', r'\1', m[2])).lower()
    for r in R:   # 公告を載せるホームページの住所
        if TAG in r[0]:
            v = half(r[-1]); a = v.find('公告'); b = v.find('株主に対する特典')
            m = hit(v[a if a >= 0 else 0:b if b > a else None])
            if m: return top(m)
    for r in R:   # なければ「当社ホームページ（https://…）」
        v = half(r[-1])
        for m in URL.finditer(v):
            if re.search(r'当社(グループ)?の?(公式)?(ホームページ|ウェブサイト|ウエブサイト|Webサイト|WEBサイト|HP|サイト|コーポレートサイト)', v[max(0, m.start() - 24):m.start()]) and not OUTER.search(m[0].lower()): return top(m)
    return None
CO = {}
def table(doc):
    z = get(doc, 5)
    if not z: return None
    return [r for m in z.namelist() if 'jpcrp' in m and m.endswith('.csv') for r in csv.reader(io.StringIO(z.read(m).decode('utf-16')), delimiter='\t') if len(r) > 2]
def read(doc, c):   # (優待の中身, 配当)
    R = table(doc)
    if R is None: return None
    CO[c] = [market(R), site(R)]
    d = divs(R); v = next((r[-1] for r in R if TAG in r[0] and '特典' in r[-1]), None)
    if v is None: return (None, d) if d else None
    return yutai(doc, v), d
def yutai(doc, v):
    t = half(v[v.find('株主に対する特典') + 8:]); s = bare(t)
    if not s or NONE.match(s): return []
    h = re.split(r'単元未満|定款', t)[0]
    z = get(doc, 1)
    for m in z.namelist() if z else []:
        if 'PublicDoc' in m and m.endswith('.htm'):
            x = z.read(m).decode('utf-8', 'ignore')
            if TAG in x:
                L = pick(x)
                if L is None: continue
                f = bare(''.join(str(a) for a in L))
                if f and NONE.match(f): return []   # CSVでは中身があったので、空のときは「なし」とは言わない
                return small(L) if len(f) > 24 or re.search(r'\d', f) else 0
    return 0

def main():
    if not E.KEY: print('EDINET_KEY がまだ入っていません。何もしません'); return
    csv.field_size_limit(10 ** 9); os.makedirs('edinet', exist_ok=True); C = E.codes()
    if not C: sys.exit('会社の一覧を取れませんでした')
    S = E.load('edinet/y-state.json', {}); done = set(S.get('days') or []); wait = {x[1]: x for x in S.get('wait') or []}
    for i in range(400, 0, -1):   # 有価証券報告書は年1回なので、1年と少し前から
        d = E.TODAY - dt.timedelta(days=i); s = d.isoformat()
        if s in done or d.weekday() > 4: continue
        b = E.get(E.API + '?' + urllib.parse.urlencode({'date': s, 'type': 2, 'Subscription-Key': E.KEY})); time.sleep(WAIT)
        try: R = json.loads(b)['results']
        except Exception: print('一覧を取れない日', s); continue
        for r in R:
            x = C.get(r.get('edinetCode') or '')
            if r.get('docTypeCode') == '120' and x and r.get('csvFlag') == '1' and r.get('withdrawalStatus') == '0': wait[x[0]] = [s, x[0], r['docID']]
        done.add(s)
    G = {}; ok = ng = 0; live = {x[0] for x in C.values()}
    for f in os.listdir('edinet'):
        m = re.fullmatch(r'y-(\w)\.json', f)
        if m: G[m[1]] = {c: v for c, v in (E.load('edinet/' + f, {}).get('list') or {}).items() if c in live}
    CO.update({c: v for c, v in (E.load('edinet/co.json', {}).get('list') or {}).items() if c in live})
    def save():
        E.dump('edinet/co.json', {'source': NOTE, 'list': dict(sorted(CO.items()))})
        for g, L in G.items(): E.dump(f'edinet/y-{g}.json', {'source': NOTE, 'list': dict(sorted(L.items()))})
        lim = (E.TODAY - dt.timedelta(days=400)).isoformat()
        E.dump('edinet/y-state.json', {'days': sorted(x for x in done if x >= lim), 'wait': sorted(wait.values())})
    for n, (s, c, doc) in enumerate(sorted(wait.values(), reverse=True)[:LIMIT], 1):
        try: t = read(doc, c)
        except Exception as e: print('読めない', c, doc, type(e).__name__); t = None
        if t is None: ng += 1
        else: ok += 1; G.setdefault(c[0].upper(), {})[c] = [s, doc, *t]
        del wait[c]
        if n % 25 == 0: save()   # 途中で止まっても、読んだ分は残す
    left = LIMIT - ok - ng; B = [(v[0], c, v[1]) for L in G.values() for c, v in L.items() if c not in CO]   # 市場と公式サイトを、まだ読んでいない会社
    for n, (s, c, doc) in enumerate(sorted(B, reverse=True)[:max(left, 0)], 1):
        try: R = table(doc)
        except Exception as e: print('読めない', c, doc, type(e).__name__); R = None
        if R is not None: CO[c] = [market(R), site(R)]
        if n % 25 == 0: save()
    save(); print(f'市場と公式サイト {len(CO)}社（市場なし {sum(1 for v in CO.values() if not v[0])}・サイトなし {sum(1 for v in CO.values() if not v[1])}）・残り {max(len(B) - max(left, 0), 0)}社')
    A = [v for x in G.values() for v in x.values()]
    print(f'読めた {ok}・欄がない {ng}・残り {len(wait)} / 全部で {len(A)}社（優待あり {sum(1 for v in A if v[2] not in ([], None))}社、内容なし {sum(1 for v in A if v[2] == 0)}社）')
if __name__ == '__main__': main()
