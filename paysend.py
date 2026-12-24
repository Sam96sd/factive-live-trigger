#!/usr/bin/env python3
"""
Automatic WhatsApp (Gallabox) to new accounts that did not pay — Samer 26/11/2026.

Replaces the dashboard's own reminder (Gallabox templates pending_payment_male/female, full Latin name, two buttons)
with two plain messages that use the first name:
  • TRIED  — a subscription that is not Paid (Pending/Canceled/Expired), ~TRIED_MIN (15; 35 until 16/12) min after it was created
             → factive_paylist_tried_m / _f («شفت إنك حاولت تشترك وما اكتملت عملية الدفع…»).
  • ACCT   — an account with no subscription at all, ACCT_MIN (30; 60 until 18/12) min after it was created
             → factive_paylist_acct_m / _f («شفت إنك سويت حساب بموقعنا وما كملت اشتراكك…»).
Skipped: paid since, deleted/test accounts, no phone, US numbers (+1, Meta blocks marketing there).
Contact rule (25/12, Samer; before: open Gallabox chat in the last 3 h, 22/12): any contact in the last CONTACT_DAYS (7) days
→ no automatic message, the staff get an e-mail instead (HOT below). Contact = a staff member wrote on Gallabox, the person
wrote on Gallabox, or a staff member marked «أرسلت» in مِرسال (WhatsApp Business). Looked up again on every run; if any of
the lookups fails, nothing is sent in that run. Not visible: chats started by hand on a phone, outside مِرسال.
First name (16/12, Samer): Arabic from the dashboard / names_ar.json → else the Arabic name of the waitlist / offer
sign-up with the same phone → else the Latin first name as written («Magdi»). Until 16/12 a Latin name got nothing.
HOT (16/12, Samer; widened 25/12): someone with a contact (rule above) tries to pay without finishing (after HOT_MIN min) or
opens an account without subscribing (after ACCT_MIN min) → one e-mail to customer service (private repo workflow
hot-pay.yml, CS_MAIL_TO), so they carry on in the same chat. Once per person and kind per 7 days. Switch: PAYSEND_HOT ('1').
Rejected (24/12): Gallabox answers HTTP 421 for one person (seen on a contact whose «Marketing Opt-In» is No) → that person
is not tried again for KEEP_DAYS days and stays with the staff list. The run is red only if the reason isn't opt-in.
Gender (02/12/2026): most new accounts have none → gender.resolve() (dashboard, then the waitlist sign-up with the
same phone, then the Arabic first name). Still unknown → not sent automatically (staff list only).
One message of each kind per person per KEEP_DAYS (7) days.

State: .paysend-state.json = {hmac(kind:client_id): sent_at}, kept between runs in the Actions cache (never committed).
The HMAC key is the GATEWAY_KEY secret, so the file holds no ids, names or numbers.
Catch-up window: WINDOW_MIN (120) min, so a missed run is picked up by the next one.

PRIVACY: this repository and its logs are public. Prints counts only — never a name, phone or e-mail.
Secrets: DASH_EMAIL, DASH_PASSWORD, GATEWAY_KEY, GB_API_KEY, GB_API_SECRET, GB_CHANNEL_ID.
Switches (repo variables): PAYSEND_TRIED, PAYSEND_ACCT ('1' = send). Standard library only.
"""
import os, sys, json, re, hmac, hashlib, datetime, urllib.request, urllib.parse, urllib.error
from pathlib import Path

import paylist as P            # login(), pages(), when(), digits(), is_test(), first_name()
import gender as G             # resolve(): dashboard → waitlist by phone → first name
import junk as J               # fake name / number rules of the daily list (10/12/2026)

TRIED_MIN = int(os.environ.get('PAYSEND_TRIED_MIN', '15'))   # 16/12 (Samer): 35 → 15
ACCT_MIN = int(os.environ.get('PAYSEND_ACCT_MIN', '30'))    # 18/12 (Samer): 60 → 30
WINDOW_MIN = int(os.environ.get('PAYSEND_WINDOW_MIN', '120'))
CONTACT_DAYS = int(os.environ.get('PAYSEND_CONTACT_DAYS') or '7')   # 25/12 (Samer): any contact in the last week
KEEP_DAYS = 7
HOT_MIN = int(os.environ.get('PAYSEND_HOT_MIN', '5'))        # give a payment in progress 5 min before alerting
HOT_WINDOW_MIN = 120
PRIVATE_REPO, HOT_WF = 'Sam96sd/factive-daily-cloud', 'hot-pay.yml'
KW = datetime.timezone(datetime.timedelta(hours=3))
# When the dashboard's old reminder templates were deleted (repo variable PAYSEND_OLD_OFF, ISO time). A dashboard
# reminder recorded before this moment really went out, so that attempt gets no second message from us.
OLD_OFF = datetime.datetime.fromisoformat(os.environ.get('PAYSEND_OLD_OFF') or '2100-01-01T00:00:00+00:00')
DRY = '--dry-run' in sys.argv
STATE = Path(os.environ.get('PAYSEND_STATE', '.paysend-state.json'))
GB_API = 'https://server.gallabox.com/devapi'
NAMES_URL = 'https://sam96sd.github.io/WhatsAppSendingTool/names_ar.json'
TPL = {('tried', 'M'): 'factive_paylist_tried_m', ('tried', 'F'): 'factive_paylist_tried_f',
       ('acct', 'M'): 'factive_paylist_acct_m', ('acct', 'F'): 'factive_paylist_acct_f'}
# مِرسال («أرسلت» marks). The key is public by design (it is in the public مِرسال page) and opens only the marks tab.
# '' = the customer-service file; the others are the staff's own lists (LIST_SHEETS in مِرسال's index.html — keep in step).
MIRSAL_MK = 'mk_Y6gVj4W0oo3qFAmcqocTjKOk'
MIRSAL_LISTS = ('', '1Pdml4S2JB-Cj9pKgSZGzBcOrojgYLl-c2uzt5Fyi-i0', '1gcb93qB4WVajjLMJ9rwbHsKlmGlGHaJqdLxGS21XlU4',
                '1eDL10t4KJ1jme6pPuqCxXXS45POI5Dv5WwKV-0XhSEE')
AR = re.compile(r'[؀-ۿ]')


def on(kind):
    return os.environ.get('PAYSEND_' + kind.upper(), '0').strip() == '1'


# ----------------------------------------------------------------------------- names (same rules as gallabox.first_name_ar)
_NAMES, _FAM = None, set()


def names():
    global _NAMES, _FAM
    if _NAMES is None:
        try:
            raw = json.loads(urllib.request.urlopen(NAMES_URL, timeout=30).read().decode('utf-8'))
        except Exception:
            raw = {}
        _NAMES = {k.lower(): v for k, v in raw.items() if not k.startswith('_')}
        _FAM = {re.sub(r'[^a-z0-9]', '', str(x).lower()) for x in raw.get('_عائلات', [])}
    return _NAMES


def key(tok):
    return re.sub(r'[^a-z0-9]', '', tok.lower())


def is_family(tok):
    names(); k = key(tok)
    return k not in _NAMES and (k in _FAM or (len(k) > 5 and k[:2] in ('al', 'el')))


def arabic_first(c, female):
    """Arabic first name for the template, or '' (→ not sent automatically)."""
    fn = P.first_name(c)
    if AR.search(fn):
        return fn
    parts = re.sub(r'\s+', ' ', str(c.get('full_name') or c.get('first_name') or '')).strip().split(' ')
    parts = [p for p in parts if p]
    if not parts:
        return ''
    tok = parts[0]
    if is_family(tok) and len(parts) > 1:
        tok = parts[1]
        if AR.search(tok):
            return tok
    if key(tok) in ('alaa', 'ala2', 'alaa2'):
        return 'آلاء' if female else 'علاء'
    return names().get(key(tok), '')


def wait_first(ph):
    """Arabic first name from the waitlist / offer sign-up with this phone, or ''."""
    nm = G.waitlist_names().get(ph[-8:], '')
    if not AR.search(nm) or J.is_junk(nm, ph):
        return ''
    return P.first_name({'first_name': '', 'full_name': nm})


def latin_first(c):
    """The Latin first name as written, capitalised («magdi» → «Magdi»); family words such as Al… skipped."""
    parts = [p for p in re.sub(r'\s+', ' ', str(c.get('full_name') or c.get('first_name') or '')).strip().split(' ') if p]
    if not parts:
        return ''
    tok = parts[1] if is_family(parts[0]) and len(parts) > 1 else parts[0]
    if not re.fullmatch(r'[A-Za-z]{2,}', tok):
        return ''
    return tok[:1].upper() + tok[1:].lower()


# ----------------------------------------------------------------------------- state
def load_state(now):
    try:
        st = json.loads(STATE.read_text(encoding='utf-8'))
    except Exception:
        st = {}
    old = now - datetime.timedelta(days=KEEP_DAYS)
    return {k: v for k, v in st.items() if P.when(v) >= old}


def save_state(st):
    if not DRY:
        STATE.write_text(json.dumps(st, sort_keys=True), encoding='utf-8')


def mark(kind, cid):
    return hmac.new(os.environ['GATEWAY_KEY'].encode(), f'{kind}:{cid}'.encode(), hashlib.sha256).hexdigest()[:24]


# ----------------------------------------------------------------------------- gallabox
# The log is public: of a rejection text only these words are printed, so a name or number can never appear.
SAFE = set('''contact recipient user customer number phone invalid valid not no is has have been does did cannot can to for from
opt opted optin optout in out marketing consent message messages template templates allowed permitted blocked block limit
exceeded reached credit credits balance insufficient plan subscription channel conversation window closed whatsapp error
code account disabled paused rejected unsubscribed subscribed failed send sending misdirected request duplicate already
exists found missing required country'''.split())


def reject_reason(txt):
    """(kind, words): kind 'optin' or 'unknown'; words = the allow-listed words of the answer only."""
    low = re.sub(r'([a-z])([A-Z])', r'\1 \2', txt or '').lower()
    kind = 'optin' if re.search(r'\bopt(ed|s)?[\s_-]*(in|out)\b|unsubscribed', low) else 'unknown'
    return kind, ' '.join([w for w in re.findall(r'[a-z]+', low) if w in SAFE][:30])


def gb_send(tpl, name, phone, fn):
    body = {'channelId': os.environ['GB_CHANNEL_ID'], 'channelType': 'whatsapp',
            'recipient': {'name': name or fn, 'phone': phone},
            'whatsapp': {'type': 'template', 'template': {'templateName': tpl, 'bodyValues': {'first_name': fn}}}}
    req = urllib.request.Request(GB_API + '/messages/whatsapp', data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                 headers={'apiKey': os.environ['GB_API_KEY'], 'apiSecret': os.environ['GB_API_SECRET'],
                                          'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            ok = r.status in (200, 201, 202)
            try:
                j = json.loads(r.read().decode('utf-8') or '{}')
            except Exception:
                j = {}
            return ok, str(j.get('id') or ''), str(j.get('status') or 'accepted').lower()
    except urllib.error.HTTPError as e:
        if e.code == 421:                         # this person is refused, not a fault of the run
            try:
                kind, words = reject_reason(e.read().decode('utf-8', 'replace'))
            except Exception:
                kind, words = 'unknown', ''
            print('gallabox http 421 · reason: %s · words: %s' % (kind, words or '-'))
            return False, '', 'rejected-' + kind
        print('gallabox http', e.code)            # status code only
        return False, '', ''


# ----------------------------------------------------------------------------- PaySent (Samer 16/12/2026)
# Every automatic message is recorded through the gateway (tab PaySent: time, last 8 digits, kind, status, Gallabox id),
# so the staff lists («💳 لم يكمل الدفع» and «مواعيد اليوم») can write جالابوكس: ردّ / وصلته وما ردّ / ما وصلته.
FINAL = ('delivered', 'read', 'failed')


def iso(t):
    return t.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def gw_post_paysent(rows):
    if not rows or DRY:
        return 0
    body = json.dumps({'rows': rows}, ensure_ascii=False).encode('utf-8')
    q = urllib.parse.urlencode({'key': os.environ['GATEWAY_KEY'], 'mode': 'paysent'})
    st, txt = P.http(os.environ['GATEWAY_URL'] + '?' + q, body, {'Content-Type': 'application/json'}, timeout=120)
    j = json.loads(txt) if txt.strip().startswith('{') else {'error': 'non-json'}
    if j.get('error'):
        print('paysent record failed'); return 0
    return int(j.get('added', 0)) + int(j.get('updated', 0))


def gb_status(gid):
    """Gallabox delivery status of one message, or None if this API key may not read it."""
    acc = os.environ.get('GB_ACCOUNT_ID', '').strip()
    if not acc:
        return None
    req = urllib.request.Request(f'{GB_API}/accounts/{acc}/messages/{gid}/status',
                                 headers={'apiKey': os.environ['GB_API_KEY'], 'apiSecret': os.environ['GB_API_SECRET']})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return str(json.loads(r.read().decode('utf-8') or '{}').get('status') or '').lower() or 'unknown'
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None
        return 'unknown'


def refresh_statuses(now):
    """Re-read the status of the last 2 days' messages that are not final yet (at most 40 per run)."""
    try:
        rows = P.gateway_rows('paysent', 2)
    except Exception as ex:
        print('paysent read failed:', type(ex).__name__); return []
    out, n = [], 0
    for r in rows:
        if len(r) < 5 or not r[4] or str(r[3]).lower() in FINAL or P.when(r[0]) > now - datetime.timedelta(minutes=2):
            continue
        if n >= 40:
            break
        st = gb_status(r[4]); n += 1
        if st is None:
            print('gallabox status: not readable with this key (GB_ACCOUNT_ID missing or no access)'); break
        if st != str(r[3]).lower():
            out.append([r[0], r[1], r[2], st, r[4]])
    return out


def backfill(now, st):
    """One-off (workflow input backfill): record the sends of the last KEEP_DAYS days that are only in the state file
    (HMAC keys) — matched back to the dashboard's clients/subscriptions. Status unknown → 'accepted'."""
    tok = P.login(); since = now - datetime.timedelta(days=KEEP_DAYS + 1)
    clients = P.pages(tok, 'clients', since); subs = P.pages(tok, 'subscriptions', since)
    phone = {str(c.get('_id')): P.digits(c.get('mobile_number')) for c in clients}
    for s in subs:
        ci = s.get('client_info') or {}
        phone.setdefault(str(s.get('client_id')), P.digits(ci.get('mobile_number')))
    rows = []
    for cid, ph in phone.items():
        for kind in ('tried', 'acct'):
            t = st.get(mark(kind, cid))
            if t and len(ph) >= 8:
                rows.append([iso(P.when(t)), ph, kind, 'accepted', ''])
    return rows


# ----------------------------------------------------------------------------- main
# ----------------------------------------------------------------------------- HOT: ready to pay and chatting (16/12)
def gh(path, body):
    req = urllib.request.Request('https://api.github.com/repos/' + PRIVATE_REPO + path, data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                                          'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28',
                                          'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.status


def kw(t):
    return t.astimezone(KW).strftime('%d/%m %H:%M')


def contacts(now):
    """last 8 digits → {'cust': time, 'staff': time, 'mirsal': (time, staff name)} = newest contact of each sort in the last
    CONTACT_DAYS days. Gallabox: from the person (Replies) or from a staff member (StaffSent; bot, templates and our own API
    sends don't count). مِرسال: «أرسلت» marks. Raises if any source can't be read (then nothing is sent)."""
    since, out, conv = now - datetime.timedelta(days=CONTACT_DAYS), {}, {}

    def put(k, sort, t, who=None):
        old = out.setdefault(k, {}).get(sort)
        if old is None or t > (old[0] if who is not None else old):
            out[k][sort] = (t, who) if who is not None else t

    n = {'cust': 0, 'staff': 0, 'staff without number': 0, 'mirsal': 0}
    for r in P.gateway_rows('replies', CONTACT_DAYS + 1):
        k, t = P.digits(r[1])[-8:], P.when(r[0])
        if len(k) != 8:
            continue
        if len(r) > 4 and r[4]:
            conv[str(r[4])] = k
        if t >= since:
            put(k, 'cust', t); n['cust'] += 1
    q = urllib.parse.urlencode({'key': os.environ['GATEWAY_KEY'], 'mode': 'staffsent', 'hours': CONTACT_DAYS * 24})
    j = json.loads(P.http(os.environ['GATEWAY_URL'] + '?' + q, timeout=120)[1])
    if j.get('error') or 'rows' not in j:
        raise RuntimeError('staffsent')
    oldest = now
    for t, k, c in j['rows']:
        k, t = k if len(k) == 8 else conv.get(c, ''), P.when(t)
        oldest = min(oldest, t)
        if not k:
            n['staff without number'] += 1
        elif t >= since:
            put(k, 'staff', t); n['staff'] += 1
    for ls in MIRSAL_LISTS:
        q = {'mk': MIRSAL_MK, 'mode': 'marks', 'days': CONTACT_DAYS + 1}
        if ls:
            q['ls'] = ls
        j = json.loads(P.http(os.environ['GATEWAY_URL'] + '?' + urllib.parse.urlencode(q), timeout=120)[1])
        if not j.get('ok') or not isinstance(j.get('marks'), dict):
            raise RuntimeError('mirsal')
        for k, m in j['marks'].items():
            if m[0] == 'sent' and len(k) == 8 and P.when(m[3]) >= since:
                put(k, 'mirsal', P.when(m[3]), str(m[1] or '')); n['mirsal'] += 1
    # the gateway returns at most the last 3000 StaffSent rows: «staff since» far below CONTACT_DAYS days = raise that limit
    print('contacts in the last %d days: people %d · ' % (CONTACT_DAYS, len(out)) + ' · '.join(f'{k}: {v}' for k, v in n.items())
          + ' · staff since %.1f days' % ((now - oldest).total_seconds() / 86400))
    return {k: v for k, v in out.items() if v}


def hot_leads(now, subs, by, st, clients=(), book=None):
    """[(state mark, row)] — people with a contact in the last CONTACT_DAYS days who tried to pay HOT_MIN..HOT_MIN+HOT_WINDOW_MIN
    ago (newest attempt, nothing paid since), or opened an account ACCT_MIN..ACCT_MIN+WINDOW_MIN ago without subscribing.
    book() → the contacts; called only when there is somebody to check."""
    lo, hi = now - datetime.timedelta(minutes=HOT_MIN + HOT_WINDOW_MIN), now - datetime.timedelta(minutes=HOT_MIN)
    cand, seen = [], set()

    def add(kind, cid, s, c, at):
        m, ph = mark('hot' if kind == 'tried' else 'hotacct', cid), P.digits(c.get('mobile_number'))
        if m in st or P.is_test(c) or len(ph) < 8 or J.is_junk(c.get('full_name') or c.get('first_name'), ph):
            return
        cand.append((m, kind, cid, s, c, ph, P.when(at)))

    for s in sorted(subs, key=lambda s: P.when(s.get('created_at')), reverse=True):
        cid = str(s.get('client_id'))
        if s.get('payment_status') == 'Paid' or cid in seen or not (lo <= P.when(s.get('created_at')) <= hi):
            continue
        seen.add(cid)
        t0 = P.when(s.get('created_at')) - datetime.timedelta(minutes=1)
        if any(x.get('payment_status') == 'Paid' and P.when(x.get('created_at')) >= t0 for x in by.get(cid, [])):
            continue
        add('tried', cid, s, s.get('client_info') or {}, s.get('created_at'))
    lo, hi = now - datetime.timedelta(minutes=ACCT_MIN + WINDOW_MIN), now - datetime.timedelta(minutes=ACCT_MIN)
    for c in clients:
        cid = str(c.get('_id'))
        if lo <= P.when(c.get('created_at')) <= hi and not by.get(cid):
            add('acct', cid, {}, c, c.get('created_at'))
    if not cand:
        return []
    book = book() if book else contacts(now)
    out = []
    for m, kind, cid, s, c, ph, at in cand:
        b = book.get(ph[-8:])
        if not b:
            continue
        pk = s.get('package_info') or {}
        usd = s.get('invoice_value_usd')
        mir = b.get('mirsal')
        out.append((m, {'kind': kind, 'name': str(c.get('full_name') or c.get('first_name') or ''), 'phone': ph,
                        'pkg': str(pk.get('name_ar') or pk.get('name_en') or ''),
                        'months': str(s.get('duration_months') or ''), 'method': str(s.get('payment_method') or ''),
                        'usd': ('$%g' % float(usd)) if usd else '', 'status': str(s.get('payment_status') or ''),
                        'attempt': kw(at), 'last': kw(b['cust']) if b.get('cust') else '',
                        'staff': kw(b['staff']) if b.get('staff') else '',
                        'mirsal': kw(mir[0]) if mir else '', 'mirsal_who': mir[1] if mir else '',
                        'auto': any(mark(x, cid) in st for x in ('tried', 'acct'))}))
    return out


def self_test():
    """--test-self: send the «account only» men's template once to Samer's own number (secret PAYSEND_TEST_PHONE)."""
    ok = gb_send(TPL[('acct', 'M')], 'SAMER SAAD', P.digits(os.environ['PAYSEND_TEST_PHONE']), 'سامر')[0]
    print('test send:', 'accepted' if ok else 'FAILED')
    return 0 if ok else 1


def main():
    if '--test-self' in sys.argv:
        return self_test()
    now = datetime.datetime.now(datetime.timezone.utc)
    st = load_state(now)
    tok = P.login()
    oldest = now - datetime.timedelta(minutes=max(TRIED_MIN, ACCT_MIN) + WINDOW_MIN + 60)
    clients = P.pages(tok, 'clients', oldest)
    subs = P.pages(tok, 'subscriptions', oldest)
    by = {}
    for s in subs:
        by.setdefault(str(s.get('client_id')), []).append(s)

    todo = []                                    # (kind, client_id, client dict)
    # TRIED: newest unpaid subscription per client, created TRIED_MIN..TRIED_MIN+WINDOW_MIN ago, nothing paid since
    lo, hi = now - datetime.timedelta(minutes=TRIED_MIN + WINDOW_MIN), now - datetime.timedelta(minutes=TRIED_MIN)
    seen, n_old = set(), 0
    for s in sorted(subs, key=lambda s: P.when(s.get('created_at')), reverse=True):
        cid = str(s.get('client_id'))
        if s.get('payment_status') == 'Paid' or cid in seen or not (lo <= P.when(s.get('created_at')) <= hi):
            continue
        seen.add(cid)
        t0 = P.when(s.get('created_at')) - datetime.timedelta(minutes=1)
        if any(x.get('payment_status') == 'Paid' and P.when(x.get('created_at')) >= t0 for x in by.get(cid, [])):
            continue
        # the dashboard's own reminder (old templates pending_payment_*) went out before they were deleted → not again
        if s.get('whatsapp_payment_reminder_sent_at') and P.when(s.get('whatsapp_payment_reminder_sent_at')) < OLD_OFF:
            n_old += 1; continue
        todo.append(('tried', cid, s.get('client_info') or {}))
    # ACCT: account created ACCT_MIN..ACCT_MIN+WINDOW_MIN ago with no subscription at all
    lo, hi = now - datetime.timedelta(minutes=ACCT_MIN + WINDOW_MIN), now - datetime.timedelta(minutes=ACCT_MIN)
    for c in clients:
        cid = str(c.get('_id'))
        if lo <= P.when(c.get('created_at')) <= hi and not by.get(cid):
            todo.append(('acct', cid, c))

    n = {k: 0 for k in ('due', 'already', 'test', 'nophone', 'fake', 'us', 'contact', 'contactfail', 'nogender', 'noname', 'off', 'sent', 'rejected', 'failed')}
    n_unk = 0                                     # rejected for a reason we don't know → the run ends red, once
    log = []                                      # PaySent rows of this run
    per = {'tried': 0, 'acct': 0}
    gsrc = {'dash': 0, 'waitlist': 0, 'name': 0, 'unknown': 0}
    nsrc = {'dash': 0, 'waitlist': 0, 'latin': 0, 'none': 0}
    # HOT first: the alert must not wait for the WhatsApp sends below
    memo = {}                                     # contacts are read once per run, only when somebody needs the check

    def book():
        if 'v' not in memo:
            try:
                memo['v'] = contacts(now)
            except Exception as ex:
                memo['v'] = None; print('contact lookup failed, nothing sent in this run:', type(ex).__name__)
        if memo['v'] is None:
            raise RuntimeError('contacts')
        return memo['v']

    n_hot, hot_note = 0, ''
    try:
        hot = hot_leads(now, subs, by, st, clients, book)
    except Exception as ex:
        hot, hot_note = [], ' (check failed: %s)' % type(ex).__name__
    if hot and not DRY and on('hot'):
        try:
            code = gh('/actions/workflows/%s/dispatches' % HOT_WF,
                      {'ref': 'main', 'inputs': {'rows': json.dumps([r for _, r in hot], ensure_ascii=False)}})
            if code in (200, 201, 204):
                for m, _ in hot:
                    st[m] = now.isoformat()
                save_state(st); n_hot = len(hot)
            else:
                hot_note = ' (dispatch HTTP %s)' % code
        except Exception as ex:
            hot_note = ' (dispatch failed: %s)' % type(ex).__name__
    for kind, cid, c in todo:
        n['due'] += 1
        m = mark(kind, cid)
        if m in st or mark('rej', cid) in st:
            n['already'] += 1; continue
        if P.is_test(c):
            n['test'] += 1; continue
        ph = P.digits(c.get('mobile_number'))
        if len(ph) < 8:
            n['nophone'] += 1; continue
        if J.is_junk(c.get('full_name') or c.get('first_name'), ph):   # fake name or number → no WhatsApp (Samer 10/12)
            n['fake'] += 1; continue
        if ph.startswith('1') and len(ph) == 11:
            n['us'] += 1; continue
        try:
            known = ph[-8:] in book()
        except Exception:                                   # not marked → the next run (10 min) tries again
            n['contactfail'] += 1; continue
        if known:                                           # the staff are on it (HOT e-mail), nothing automatic
            n['contact'] += 1; continue
        # gender: dashboard → waitlist sign-up with this phone → Arabic first name; unknown → staff only (Samer 02/12)
        ar = arabic_first(c, False) or wait_first(ph)
        g, src = G.resolve(c, ar)
        gsrc[src] += 1
        if not g:
            n['nogender'] += 1; continue
        female = g == 'F'
        fn = arabic_first(c, female)
        if fn:
            nsrc['dash'] += 1
        else:
            fn = wait_first(ph)
            if fn:
                nsrc['waitlist'] += 1
            else:
                fn = latin_first(c)
                nsrc['latin' if fn else 'none'] += 1
        if not fn:
            n['noname'] += 1; continue
        if DRY:
            per[kind] += 1; continue
        if not on(kind):
            n['off'] += 1; continue
        ok, gid, gst = gb_send(TPL[(kind, 'F' if female else 'M')], c.get('full_name') or fn, ph, fn)
        if ok:
            st[m] = now.isoformat(); save_state(st)        # saved after every send, so a crash can't cause a repeat
            n['sent'] += 1; per[kind] += 1
            log.append([iso(now), ph, kind, gst or 'accepted', gid])
        elif gst.startswith('rejected'):
            st[mark('rej', cid)] = now.isoformat(); save_state(st)      # both kinds, KEEP_DAYS days
            n['rejected'] += 1; n_unk += gst != 'rejected-optin'
        else:
            n['failed'] += 1
    save_state(st)
    if not DRY:
        upd = refresh_statuses(now)
        bf = backfill(now, st) if '--backfill' in sys.argv else []
        try:
            rec = gw_post_paysent(log + upd + bf)
        except Exception as ex:
            rec = 0; print('paysent record failed:', type(ex).__name__)
        print('paysent recorded: new %d · status updates %d · backfill %d · gateway rows touched %d' % (len(log), len(upd), len(bf), rec))
    print('switches: tried=%s acct=%s' % (on('tried'), on('acct')))
    print('tried already reminded by the dashboard:', n_old)
    print('gender from: ' + ' · '.join(f'{k}: {v}' for k, v in gsrc.items()))
    print('first name from: ' + ' · '.join(f'{k}: {v}' for k, v in nsrc.items()))
    print('hot (in contact + did not finish, e-mail to staff): found %d · e-mailed %d · switch %s%s'
          % (len(hot), n_hot, on('hot'), hot_note))
    if DRY:
        print('waitlist numbers with a gender (lookup check):', len(G.waitlist()))
        try:
            book()                                          # prints the counts of every source
        except Exception:
            pass
    print(' · '.join(f'{k}: {v}' for k, v in n.items()) + f' · tried: {per["tried"]} · acct: {per["acct"]}'
          + (' (dry run: would send)' if DRY else ''))
    return 1 if n['failed'] or n_unk else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as ex:
        print('error:', type(ex).__name__)          # type only — the log is public
        sys.exit(1)
