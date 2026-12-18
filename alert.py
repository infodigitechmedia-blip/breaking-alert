# -*- coding: utf-8 -*-
"""
ब्रेकिंग न्यूज़ अलर्ट -> WhatsApp (CallMeBot)
हर 10 मिनट में बड़े हिंदी चैनलों के RSS देखता है।
- बड़ी खबर: जो खबर कम से कम MIN_SOURCES अलग चैनलों पर एक साथ आए।
- वायरल खबर: वायरल/ट्रेंडिंग सेक्शन की "वायरल" वाली खबर (दिन में अधिकतम 8)।
- मध्य प्रदेश: MP की खबर जो कम से कम 2 चैनलों पर हो (दिन में अधिकतम 15)।
- हिंदी में न मिले तो अंग्रेज़ी चैनलों की बड़ी खबर, हिंदी अनुवाद के साथ।
सिर्फ़ Python की standard library इस्तेमाल होती है (कोई pip install नहीं)।
"""
import os, re, json, time, html, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

# ---------------- सेटिंग ----------------
MIN_SOURCES = int(os.getenv('MIN_SOURCES', '3'))        # कितने चैनलों पर आए तो "बड़ी खबर"
VIRAL_ON = os.getenv('VIRAL_ALERTS', 'on').lower() != 'off'
VIRAL_MIN_SOURCES = int(os.getenv('VIRAL_MIN_SOURCES', '1'))
MP_ON = os.getenv('MP_ALERTS', 'on').lower() != 'off'
MP_MIN_SOURCES = int(os.getenv('MP_MIN_SOURCES', '2'))
MAX_MP_PER_DAY = int(os.getenv('MAX_MP_PER_DAY', '15'))
ENGLISH_ON = os.getenv('ENGLISH_FALLBACK', 'on').lower() != 'off'
MAX_PER_RUN = int(os.getenv('MAX_PER_RUN', '5'))
MAX_VIRAL_PER_DAY = int(os.getenv('MAX_VIRAL_PER_DAY', '8'))
WINDOW_HOURS = 3                                         # कितनी पुरानी खबर तक देखें
STATE = os.getenv('STATE_FILE', 'state.json')
DRY = os.getenv('DRY_RUN') == '1'

HINDI = {
    'आज तक': 'https://www.aajtak.in/rssfeeds/?id=home',
    'ABP न्यूज़': 'https://www.abplive.com/home/feed',
    'NDTV इंडिया': 'https://feeds.feedburner.com/ndtvkhabar-latest',
    'BBC हिंदी': 'https://feeds.bbci.co.uk/hindi/rss.xml',
    'दैनिक भास्कर': 'https://www.bhaskar.com/rss-feed/1061/',
    'अमर उजाला': 'https://www.amarujala.com/rss/breaking-news.xml',
    'लाइव हिंदुस्तान': 'https://api.livehindustan.com/feeds/rss/national/rssfeed.xml',
    'इंडिया टीवी': 'https://www.indiatv.in/rssnews/topstory.xml',
    'TV9 भारतवर्ष': 'https://www.tv9hindi.com/feed',
}
VIRAL_FEEDS = {
    'ABP न्यूज़': 'https://www.abplive.com/trending/feed',
    'इंडिया टीवी': 'https://www.indiatv.in/rssnews/topstory-viral-news.xml',
    'TV9 भारतवर्ष': 'https://www.tv9hindi.com/trending/feed',
}
MP_FEEDS = {
    'अमर उजाला MP': 'https://www.amarujala.com/rss/madhya-pradesh.xml',
    'लाइव हिंदुस्तान MP': 'https://api.livehindustan.com/feeds/rss/madhya-pradesh/rssfeed.xml',
    'ABP MP': 'https://www.abplive.com/states/madhya-pradesh/feed',
    'इंडिया टीवी MP': 'https://www.indiatv.in/rssnews/topstory-madhya-pradesh.xml',
    'TV9 MP': 'https://www.tv9hindi.com/state/madhya-pradesh/feed',
}
MP_WORDS = re.compile('मध्य प्रदेश|मध्यप्रदेश|एमपी|MP |भोपाल|इंदौर|ग्वालियर|जबलपुर|उज्जैन|मुरैना|भिंड|दतिया|शिवपुरी|श्योपुर|गुना|सागर|रीवा|सतना|कटनी|छिंदवाड़ा|खंडवा|खरगोन|देवास|रतलाम|मंदसौर|नीमच|विदिशा|होशंगाबाद|नर्मदापुरम|बैतूल|सीधी|सिंगरौली|शहडोल|दमोह|छतरपुर|टीकमगढ़|पन्ना|बालाघाट|मंडला|चंबल|मोहन यादव|कूनो')

ENGLISH = {
    'India Today': 'https://www.indiatoday.in/rss/home',
    'NDTV': 'https://feeds.feedburner.com/ndtvnews-top-stories',
    'Times of India': 'https://timesofindia.indiatimes.com/rssfeedstopstories.cms',
    'Hindustan Times': 'https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml',
    'The Hindu': 'https://www.thehindu.com/news/national/feeder/default.rss',
    'Indian Express': 'https://indianexpress.com/section/india/feed/',
}

STOP = set('''के का की को में से पर और है हैं था थी थे हो गया गई गए ने भी यह ये वह वो एक इस उस लिए तक बाद साथ
कर करने किया करें जा रहा रही रहे अब नहीं कि जो तो क्या कैसे क्यों जब फिर बड़ा बड़ी बड़े लेकर बीच दिया दी दिए
खबर ख़बर न्यूज़ news live लाइव अपडेट update updates वीडियो video देखें watch breaking ब्रेकिंग आज today
the a an of to in on for and is are was with by at from as after over into its his her their be has have
says said amid new latest top india indian'''.split())
VIRAL_WORDS = ('वायरल', 'viral')

UA = {'User-Agent': 'Mozilla/5.0 (BreakingAlertBot)'}

def get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')

def clean(s):
    s = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', s or '', flags=re.S)
    s = re.sub(r'<[^>]+>', ' ', s)
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()

def parse(source, url, lang):
    out = []
    try:
        x = get(url)
    except Exception as e:
        print('feed fail', source, e); return out
    now = datetime.now(timezone.utc)
    for it in re.findall(r'<item\b.*?</item>', x, re.S)[:80]:
        tag = lambda t: (re.search(rf'<{t}\b[^>]*>(.*?)</{t}>', it, re.S) or [None, ''])[1]
        title, link = clean(tag('title')), clean(tag('link'))
        if not title or not link: continue
        pd = clean(tag('pubDate'))
        try:
            dt = parsedate_to_datetime(pd)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
            if now - dt > timedelta(hours=WINDOW_HOURS): continue
        except Exception:
            pass
        out.append(dict(src=source, title=title, link=link.split('?utm')[0], desc=clean(tag('description'))[:300], lang=lang))
    return out

def toks(s):
    s = s.lower().replace('़', '')                      # नुक़्ता हटाएँ: ख़बर = खबर
    w = re.findall(r'[ऀ-ॿ]+|[a-z]+|\d+', s)
    w = [re.sub(r'[ा-्ंँः]+$', '', t) or t for t in w]  # आख़िरी मात्रा हटाएँ (मोदी/मोद)
    return {t for t in w if len(t) >= 2 and t not in STOP}

def similar(a, b):
    sh = len(a & b)
    return sh >= 3 or (sh >= 2 and sh / max(1, min(len(a), len(b))) >= 0.5)

def cluster(items):
    cl = []
    for it in items:
        it['tk'] = toks(it['title'])
        if len(it['tk']) < 2: continue
        for c in cl:
            if any(similar(it['tk'], o['tk']) for o in c):
                c.append(it); break
        else:
            cl.append([it])
    return cl

def srcs(c): return list(dict.fromkeys(i['src'] for i in c))

def translate(t):
    try:
        q = urllib.parse.urlencode({'q': t[:450], 'langpair': 'en|hi'})
        r = json.loads(get('https://api.mymemory.translated.net/get?' + q, 20))
        h = r['responseData']['translatedText']
        if h and re.search(r'[ऀ-ॿ]', h): return html.unescape(h)
    except Exception as e:
        print('translate fail', e)
    try:                                              # दूसरा रास्ता
        q = urllib.parse.urlencode({'client': 'gtx', 'sl': 'en', 'tl': 'hi', 'dt': 't', 'q': t[:450]})
        r = json.loads(get('https://translate.googleapis.com/translate_a/single?' + q, 20))
        h = ''.join(x[0] for x in r[0] if x and x[0])
        if h and re.search(r'[\u0900-\u097f]', h): return h
    except Exception as e:
        print('translate2 fail', e)
    return None

def short(s, n=150):
    s = s.strip()
    if len(s) <= n: return s
    cut = s[:n]; k = max(cut.rfind('।'), cut.rfind('. '), cut.rfind(', '))
    return (cut[:k + 1] if k > 60 else cut.rsplit(' ', 1)[0]) + '…'

def message(kind, c, title=None, note=None):
    best = max(c, key=lambda i: (i['lang'] == 'hi', len(i['desc'])))
    title = title or best['title']
    desc = best['desc'] if best['desc'] and best['desc'][:40] not in title and (best['lang'] == 'hi' or not re.search(r'[\u0900-\u097f]', title)) else ''
    head = {'big': '🔴 *बड़ी खबर*', 'viral': '🟡 *वायरल खबर*', 'mp': '🟢 *मध्य प्रदेश*'}[kind]
    s = srcs(c); more = f' (+{len(s) - 3})' if len(s) > 3 else ''
    lines = [head, f'*{title}*']
    if desc: lines.append(short(desc))
    if note: lines.append(note)
    lines.append('📰 ' + ', '.join(s[:3]) + more)
    lines.append('🔗 ' + best['link'])
    return '\n'.join(lines)

def send(text):
    print('-----\n' + text)
    if DRY: return True
    ok = False
    phone, key = os.getenv('WHATSAPP_PHONE'), os.getenv('CALLMEBOT_APIKEY')
    if phone and key:
        try:
            u = 'https://api.callmebot.com/whatsapp.php?' + urllib.parse.urlencode({'phone': phone, 'text': text, 'apikey': key})
            r = get(u, 40); ok = 'error' not in r.lower()[:300] or 'queued' in r.lower()
            print('whatsapp:', r[:120].replace('\n', ' '))
        except Exception as e:
            print('whatsapp fail', e)
        time.sleep(4)
    topic = os.getenv('NTFY_TOPIC')                       # वैकल्पिक बैकअप: ntfy ऐप
    if topic:
        try:
            req = urllib.request.Request('https://ntfy.sh/' + topic, data=text.replace('*', '').encode('utf-8'), headers=UA)
            urllib.request.urlopen(req, timeout=20); ok = True
        except Exception as e:
            print('ntfy fail', e)
    return ok

def main():
    first = not os.path.exists(STATE)
    st = json.load(open(STATE, encoding='utf-8')) if not first else {'seen': [], 'viral_day': '', 'viral_n': 0}
    st.setdefault('mp_n', 0)
    cutoff = time.time() - 48 * 3600
    st['seen'] = [s for s in st['seen'] if s['t'] > cutoff]
    seen = [set(s['tk']) for s in st['seen']]
    already = lambda tk: any(similar(tk, s) for s in seen)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d')
    if st.get('viral_day') != today: st['viral_day'], st['viral_n'], st['mp_n'] = today, 0, 0

    hi = [i for s, u in HINDI.items() for i in parse(s, u, 'hi')]
    vi = [i for s, u in VIRAL_FEEDS.items() for i in parse(s, u, 'hi')] if VIRAL_ON else []
    print('hindi items', len(hi), 'viral items', len(vi))
    out = []   # (kind, message, tokens)

    for c in cluster(hi + vi):
        s = srcs(c); tk = set().union(*[i['tk'] for i in c])
        is_viral = any(w in i['title'].lower() for i in c for w in VIRAL_WORDS)
        core = c[0]['tk']
        if already(core): continue
        if is_viral and VIRAL_ON and len(s) >= VIRAL_MIN_SOURCES:
            out.append(('viral', message('viral', c), core, len(s)))
        elif not is_viral and len(s) >= MIN_SOURCES:
            out.append(('big', message('big', c), core, len(s)))

    if MP_ON:
        mp = [i for s, u in MP_FEEDS.items() for i in parse(s, u, 'hi')]
        mp += [dict(i) for i in hi if MP_WORDS.search(i['title'])]       # बड़े चैनलों की MP वाली खबरें भी
        print('mp items', len(mp))
        taken = [x[2] for x in out]
        for c in cluster(mp):
            s = [x.replace(' MP', '') for x in srcs(c)]
            core = c[0]['tk']
            if len(set(s)) < MP_MIN_SOURCES or already(core) or any(similar(core, t) for t in taken): continue
            for i in c: i['src'] = i['src'].replace(' MP', '')
            out.append(('mp', message('mp', c), core, len(set(s))))

    if ENGLISH_ON:
        en = [i for s, u in ENGLISH.items() for i in parse(s, u, 'en')]
        print('english items', len(en))
        for c in cluster(en):
            s = srcs(c)
            if len(s) < MIN_SOURCES or already(c[0]['tk']): continue
            hin = translate(c[0]['title'])
            htk = toks(hin) if hin else set()
            # हिंदी में यही खबर मिल गई तो हिंदी वाली हेडलाइन ही भेजें
            match = [i for i in hi if htk and (similar(i.get('tk', toks(i['title'])), htk) or len(toks(i['title'] + ' ' + i['desc'][:200]) & htk) >= 3)]
            if match and any(similar(m.get('tk', toks(m['title'])), set(x[2])) for m in match for x in out): continue
            if match and any(already(m.get('tk', toks(m['title']))) for m in match): continue
            if match:
                out.append(('big', message('big', match + c), match[0].get('tk', toks(match[0]['title'])), len(s)))
            else:
                out.append(('big', message('big', c, title=hin or c[0]['title'], note='(अंग्रेज़ी चैनलों से' + (', हिंदी अनुवाद)' if hin else ')')), c[0]['tk'] | htk, len(s)))

    out.sort(key=lambda x: ({'big': 0, 'mp': 1, 'viral': 2}[x[0]], -x[3]))
    if first:
        print('पहली बार: अभी की खबरें "देखी हुई" मानी गईं, सिर्फ़ चालू होने का मैसेज जाएगा')
        send('✅ *ब्रेकिंग न्यूज़ अलर्ट चालू हो गया*\nअब बड़ी खबर 🔴, मध्य प्रदेश 🟢 और वायरल 🟡 खबरें यहीं आएँगी।')
    else:
        n = 0
        for kind, msg, tk, _ in out:
            if n >= MAX_PER_RUN: break
            if kind == 'viral' and st['viral_n'] >= MAX_VIRAL_PER_DAY: continue
            if kind == 'mp' and st['mp_n'] >= MAX_MP_PER_DAY: continue
            if send(msg):
                n += 1
                if kind == 'viral': st['viral_n'] += 1
                if kind == 'mp': st['mp_n'] += 1
    for kind, msg, tk, _ in out:
        st['seen'].append({'t': time.time(), 'tk': sorted(tk)})
    json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)
    print('done, candidates', len(out))

if __name__ == '__main__':
    main()
