#!/usr/bin/env python3
"""
Gender for the paysend / paylist messages when the dashboard account has none (Samer 02/12/2026).

Most new accounts have no personal_info.gender until the client fills in the profile, so the masculine text went
to women (e.g. «اخوي سارة»). Order, first answer wins:
  1. the dashboard account (personal_info.gender = male / female);
  2. the waitlist / New Year offer sign-ups with the same phone (a clear first name from step 3 wins if they disagree) (last 8 digits), read through the private gateway
     (mode=rows, last LOOKBACK_DAYS days). A cell that is exactly «ذكر» or «أنثى» counts, whatever its column.
     The same number with both answers → unknown;
  3. the Arabic first name against the lists below (only clear names; ambiguous ones such as نور، صباح، وعد are in
     neither list);
  4. otherwise None → paysend sends nothing automatically (customer service has the person in «لم يكمل الدفع»),
     paylist writes a note to check before sending.
PRIVACY: prints nothing. Standard library only.
"""
import os, re, json, datetime, urllib.request, urllib.parse

LOOKBACK_DAYS = int(os.environ.get('GENDER_LOOKBACK_DAYS', '45'))
KW = datetime.timezone(datetime.timedelta(hours=3))


def norm(s):
    s = re.sub(r'[ً-ْـ]', '', str(s or '')).strip()      # tashkeel + tatweel
    return s.translate(str.maketrans('أإآىة', 'ااايه')).replace(' ', '')


FEMALE = {norm(x) for x in '''
سارة ساره فاطمة فاطمه نورة نوره مريم عائشة عايشة زينب خديجة حصة شيخة شيخه موضي منيرة لولوة لطيفة لطيفه هيا هند
دانة دانه ريم ريما رنا رنيم رهف رغد روان ريهام ريناد رزان رؤى رحاب رقية رباب رشا رانيا رولا رحمة أسماء اسماء أمل آمنة امنة
أميرة اميرة أنوار إيمان ايمان إسراء اسراء آلاء الاء بشاير بشائر بدور بدرية بثينة تهاني جميلة جواهر جوهرة حنان حلا حليمة
حياة خلود خولة دلال دعاء ديما ذكرى زهراء الزهراء زهرة سلمى سلوى سمية سميرة سهى سعاد سحر سماح سناء شهد شوق شروق شريفة
شيماء صفاء صفية ضحى عبير عزيزة علياء عهود غادة غدير غالية فجر فرح فوزية فدوى كوثر لمى لينا لين ليلى مها منى مي ميثاء
ميرة مشاعل منال ملك نادية نجلاء نجود نسرين نهى نوال نجلا نوف ندى هالة هدى هبة هيفاء وفاء ولاء وداد يسرى ياسمين جنى جود
العنود عنود الجوهرة الهنوف هنوف البندري بيبي حوراء دينا ريتاج سديم ضي غلا لجين مزنة نوير وضحى ضحية شما شماء ميسون
أبرار أروى أسيل أشواق أفراح أفنان ألطاف أمينة أنفال بتول بشرى بلقيس تالين ترتيل جمانة جنان ربى روضة ريتال ريماس زينة سمر سندس طيبة عذبة عذوب عزة مارية مروة ملاك منار مناير ميار نورهان هاجر وتين وسن وضحة يارا
'''.split()}

MALE = {norm(x) for x in '''
محمد أحمد احمد محمود مصطفى علي عمر عثمان خالد فهد فيصل سعد سعود سلمان سالم صالح ناصر نايف نواف بدر حمد حمود حمدان راشد
رشيد سيف سلطان سامي سامر طارق طلال عادل عامر عباس عيسى موسى يوسف يعقوب إبراهيم ابراهيم إسماعيل اسماعيل جاسم جابر جراح
حسن حسين حامد حازم حمزة خليفة خليل زايد زياد زيد سعيد شهاب شاهين صقر ضاري طلحة عاصم عبيد عدنان عزيز عمار عوض غانم
غازي فارس فراس فواز قاسم ماجد مازن مالك مبارك متعب مرزوق مشعل مشاري مطلق معاذ منصور مهند ناجي نبيل نادر نزار هاشم هشام
هاني وليد وائل ياسر ياسين يزيد يونس أنس انس أسامة اسامة أيمن ايمن بندر بسام تركي ثامر جمال حاتم حمدي حيدر رائد رضا ركان
زايد مهير منيع هلال حمد عوض أمير امير أمين امين أنور انور إياد اياد إيهاب ايهاب أكرم اكرم
زكريا سامح سليمان سليم شادي شريف صلاح ضياء ظافر عبدالله عدي عمرو عيد فادي فالح فرحان فلاح قيس كريم لؤي ماهر محسن مراد
مردف مشعان معن مناف منذر مهدي نافع نصار نعمان هادي همام وسام وجدي يحيى منيف دخيل عجيل هزاع شافي عايض ذياب مساعد مطر
أدهم أشرف أمجد أيوب باسل باقر بلال تامر توفيق جعفر حافظ حسان حكيم حميد خلف داود راكان رامي رياض سطام سمير شاكر شعيب شملان صادق ضرار طالب عايد عزام عماد عمران عون فهيد فوزي قصي مؤيد مروان مزيد مسعود مسفر مصعب مكتوم هيثم يزن مشبب مفلح فايز عايض حمود
'''.split()}


def by_name(first_ar):
    """'M' / 'F' / None from an Arabic first name."""
    n = norm(first_ar)
    if not n:
        return None
    if n.startswith('عبد') or n.startswith('ابو'):
        return 'M'
    if re.match(r'^[اأ]م\s', str(first_ar).strip()):        # «ام فهد» (not «امين» / «امير»)
        return 'F'
    if n in FEMALE and n not in MALE:
        return 'F'
    if n in MALE and n not in FEMALE:
        return 'M'
    return None


_WAIT = None
_WNAME = {}


def waitlist_names():
    """{last8: name written in the waitlist / offer sign-up} (newest row wins) — 16/12: Arabic name for paysend
    when the dashboard has only a Latin one."""
    waitlist()
    return _WNAME


def waitlist():
    """{last8: 'M'|'F'} from the waitlist + New Year offer tabs (gateway mode=rows). {} when the gateway is missing."""
    global _WAIT
    if _WAIT is not None:
        return _WAIT
    _WAIT = {}
    url, key = os.environ.get('GATEWAY_URL'), os.environ.get('GATEWAY_KEY')
    if not url or not key:
        return _WAIT
    since = (datetime.datetime.now(KW) - datetime.timedelta(days=LOOKBACK_DAYS)).strftime('%Y-%m-%d %H:%M:%S')
    q = urllib.parse.urlencode({'key': key, 'mode': 'rows', 'since': since, 'tail': 8000})
    try:
        with urllib.request.urlopen(url + '?' + q, timeout=90) as r:
            rows = json.loads(r.read().decode('utf-8')).get('rows', [])
    except Exception:
        return _WAIT
    seen = {}
    for row in rows:
        if not row or len(row) < 3:
            continue
        l8 = re.sub(r'\D', '', str(row[2]))[-8:]
        if len(l8) == 8 and str(row[1]).strip():
            _WNAME[l8] = str(row[1]).strip()
        cells = {str(x).strip() for x in row}
        g = 'F' if ({'أنثى', 'انثى', 'أنثي', 'انثي'} & cells) else ('M' if 'ذكر' in cells else None)
        if len(l8) == 8 and g:
            seen.setdefault(l8, set()).add(g)
    _WAIT = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
    return _WAIT


_LATIN = None
NAMES_URL = 'https://sam96sd.github.io/WhatsAppSendingTool/names_ar.json'


def latin_to_ar(tok):
    """20/12: a Latin first name («Mushabbab») → Arabic via the shared names_ar.json, or ''."""
    global _LATIN
    if _LATIN is None:
        try:
            with urllib.request.urlopen(NAMES_URL, timeout=30) as r:
                raw = json.loads(r.read().decode('utf-8'))
            _LATIN = {k.lower(): v for k, v in raw.items() if not k.startswith('_') and isinstance(v, str)}
        except Exception:
            _LATIN = {}
    return _LATIN.get(re.sub(r'[^a-z0-9]', '', str(tok or '').lower()), '')


def resolve(client, first_ar):
    """('M'|'F'|None, source) — source is 'dash', 'waitlist', 'name' or 'unknown' (for counts only).
    20/12: a Latin first name is looked up in names_ar.json first (paylist passes the name as written)."""
    if first_ar and not re.search(r'[\u0600-\u06FF]', str(first_ar)):
        first_ar = latin_to_ar(str(first_ar).split(' ')[0]) or first_ar
    g = str((client.get('personal_info') or {}).get('gender') or '').strip().lower()
    if g in ('female', 'male'):
        return ('F' if g == 'female' else 'M'), 'dash'
    l8 = re.sub(r'\D', '', str(client.get('mobile_number') or ''))[-8:]
    w = waitlist().get(l8) if len(l8) == 8 else None
    n = by_name(first_ar)
    # a clear name wins over a wrong form answer (men sometimes tick «أنثى» by mistake — same rule as run_daily.py)
    if w and (not n or n == w):
        return w, 'waitlist'
    if n:
        return n, 'name'
    return None, 'unknown'
