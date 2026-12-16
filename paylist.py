#!/usr/bin/env python3
"""
«💳 لم يكمل الدفع» — customer-service list of new accounts that did not pay (Samer 26/11/2026).

Every 2 hours (cron-job.org → workflow_dispatch; GitHub cron as backup) this rebuilds ONE fixed Google Sheet
(PAYLIST_ID in the gateway's Code.gs) through the private sheet gateway (mode=upload, target=paylist):
  • who: dashboard accounts created in the last KEEP_DAYS (3) days, at least WAIT_MIN (45) minutes ago (after the dashboard's own reminder, sent 31–40 min after a payment attempt),
         with NO Paid subscription. Deleted and test accounts are skipped. Whoever pays drops out at the next run.
  • columns (مِرسال فاكتيف format): name, wa.me, phone, email, country, signed up, status, ready message, notes,
    «جالابوكس» (16/12/2026): ردّ = he wrote to us on Gallabox / وصلته وما ردّ = paysend's message went out / ما وصلته.
  • message: asks what problem they hit, so they reply (text approved by Samer 26/11/2026).

PRIVACY: this repository and its logs are public. This script prints counts only — never a name, phone or e-mail.
Secrets: GATEWAY_URL, GATEWAY_KEY, DASH_EMAIL, DASH_PASSWORD. Standard library only.
"""
import os, sys, json, re, datetime, urllib.request, urllib.parse, urllib.error, time

import gender as G
import junk as J            # same fake name / number rules as the daily list (10/12/2026)

API = 'https://api.factive.app/api'
KEEP_DAYS = int(os.environ.get('PAYLIST_DAYS', '3'))
WAIT_MIN = int(os.environ.get('PAYLIST_WAIT_MIN', '45'))
KW = datetime.timezone(datetime.timedelta(hours=3))
TAB = 'لم يكمل الدفع'          # fixed: مِرسال keeps the «أرسلت» marks per file + tab + phone
DRY = '--dry-run' in sys.argv

MSG_M = ('السلام عليكم اخوي {fn} 🌹\nمعاك خالد من فريق فاكتيف للمدرب محمد المرزوق\n\n'
         'شفت إنك سويت حساب بموقعنا وما اكتمل اشتراكك\n'
         'بلغني شنو المشكلة اللي واجهتك حتى أساعدك ونكمل اشتراكك على طول 💐')
MSG_F = ('السلام عليكم أخت {fn} 🌹\nمعاج فاطمة من فريق فاكتيف للنساء للتدريب الرياضي\n\n'
         'شفت إنج سويتي حساب بموقعنا وما اكتمل اشتراكج\n'
         'بلغيني شنو المشكلة اللي واجهتج حتى أساعدج ونكمل اشتراكج على طول 💐')
COUNTRY = {'KW': 'الكويت', 'SA': 'السعودية', 'AE': 'الإمارات', 'QA': 'قطر', 'BH': 'البحرين', 'OM': 'عُمان',
           'US': 'أمريكا', 'GB': 'بريطانيا', 'UK': 'بريطانيا',
           'KUWAIT': 'الكويت', 'SAUDI ARABIA': 'السعودية', 'UNITED ARAB EMIRATES': 'الإمارات', 'UAE': 'الإمارات',
           'QATAR': 'قطر', 'BAHRAIN': 'البحرين', 'OMAN': 'عُمان', 'UNITED STATES': 'أمريكا', 'UNITED KINGDOM': 'بريطانيا'}


def http(url, data=None, headers=None, timeout=90):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode('utf-8')


KEY_TOKEN = 'api-key'   # 2026-12-07: read-only dashboard API key (X-API-Key, secret FACTIVE_API_KEY)
_FB = {'tok': None}       # admin-login token, only if the key is refused


def login():
    if os.environ.get('FACTIVE_API_KEY', '').strip():
        return KEY_TOKEN
    return password_login()


def password_login():
    body = json.dumps({'email': os.environ['DASH_EMAIL'], 'password': os.environ['DASH_PASSWORD'], 'role': 'admin'}).encode()
    st, txt = http(API + '/auth/login', body, {'Content-Type': 'application/json'})
    j = json.loads(txt)
    tok = j.get('accessToken') or (j.get('data') or {}).get('accessToken')
    if not tok:
        raise RuntimeError('dashboard login: no token')
    return tok


def pages(tok, path, stop_before):
    """Newest-first pages until the last item is older than stop_before. Sequential with retries (the API throttles)."""
    out, pn = [], 1
    while pn <= 40:
        for attempt in range(4):
            try:
                use_key = tok == KEY_TOKEN and not _FB['tok']
                h = {'X-API-Key': os.environ['FACTIVE_API_KEY'].strip()} if use_key else {'Authorization': 'Bearer ' + (_FB['tok'] or tok)}
                st, txt = http(f'{API}/{path}?page_size=200&page_number={pn}', headers=h)
                break
            except urllib.error.HTTPError as e:
                if use_key and e.code in (401, 403):
                    print(f'API key refused ({e.code}) - falling back to the admin login', flush=True)
                    _FB['tok'] = password_login(); continue
                if e.code == 429 and use_key and attempt < 3:
                    time.sleep(min(int(e.headers.get('x-ratelimit-reset') or 15), 60) + 1); continue
                if e.code in (429, 500, 502, 503, 521) and attempt < 3:
                    time.sleep(3 * (attempt + 1)); continue
                raise
        j = json.loads(txt)
        arr = j if isinstance(j, list) else (j.get('results') or j.get('data') or [])
        out += arr
        if len(arr) < 200 or not arr or when(arr[-1].get('created_at')) < stop_before:
            break
        pn += 1
    return out


def when(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except Exception:
        return datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def digits(s):
    return re.sub(r'\D', '', str(s or ''))


# ----------------------------------------------------------------------------- «جالابوكس» column (Samer 16/12/2026)
GB_REPLIED, GB_SENT, GB_NONE = 'جالابوكس: ردّ', 'جالابوكس: وصلته وما ردّ', 'جالابوكس: ما وصلته'


def gateway_rows(mode, days):
    q = urllib.parse.urlencode({'key': os.environ['GATEWAY_KEY'], 'mode': mode, 'days': days})
    st, txt = http(os.environ['GATEWAY_URL'] + '?' + q, timeout=120)
    j = json.loads(txt)
    if j.get('error'):
        raise RuntimeError(mode + ': ' + str(j['error'])[:40])
    return j.get('rows') or []


def gb_state(days):
    """last 8 digits → {'rep': newest Gallabox message FROM him, 'sent': newest paysend message, 'st': its status}.
    Replies = the Gallabox webhook tab; PaySent = what paysend.py recorded through the gateway."""
    m = {}
    for r in gateway_rows('replies', days):
        k, t = digits(r[1])[-8:], when(r[0])
        if len(k) == 8 and t > m.setdefault(k, {}).get('rep', when(None)):
            m[k]['rep'] = t
    for r in gateway_rows('paysent', days):
        k, t = digits(r[1])[-8:], when(r[0])
        if len(k) == 8 and t > m.setdefault(k, {}).get('sent', when(None)):
            m[k]['sent'], m[k]['st'] = t, str(r[3] if len(r) > 3 else '').lower()
    return m


GB_DAYS = 7      # 16/12 (Samer): look back 7 days before the attempt (paysend's once-per-7-days rule), not 1


def dm(t):
    return t.astimezone(KW).strftime('%d/%m')


def gb_label(m, phone, since):
    """ردّ: he wrote to us since `since`; وصلته وما ردّ: our automatic message went out since then and did not fail.
    The date (Kuwait) of that reply / message goes with it: «جالابوكس: ردّ 12/12», «جالابوكس: وصلته 12/12 وما ردّ»."""
    x = m.get(digits(phone)[-8:]) or {}
    if x.get('rep') and x['rep'] >= since:
        return GB_REPLIED + ' ' + dm(x['rep'])
    if x.get('sent') and x['sent'] >= since and x.get('st') != 'failed':
        return 'جالابوكس: وصلته ' + dm(x['sent']) + ' وما ردّ'
    return GB_NONE


def gb_kind(label):
    return GB_REPLIED if label.startswith(GB_REPLIED) else GB_SENT if label.startswith('جالابوكس: وصلته') else label


def is_test(c):
    e = str(c.get('email') or '').lower()
    return c.get('is_deleted') or 'test' in e or e.endswith('@factive.app')


PREFIX = ('عبد', 'ابو', 'أبو')


def first_name(c):
    fnf = re.sub(r'\s+', ' ', str(c.get('first_name') or '')).strip()
    full = re.sub(r'\s+', ' ', str(c.get('full_name') or '')).strip()
    for v in ((full, fnf) if fnf in PREFIX or not fnf else (fnf, full)):
        if v:
            parts = v.split(' ')
            if parts[0] in PREFIX and len(parts) > 1:      # «عبد الله» → «عبدالله», «ابو فهد» stays two words
                return parts[0] + ('' if parts[0] == 'عبد' else ' ') + parts[1]
            return parts[0]
    return ''


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    start, ready = now - datetime.timedelta(days=KEEP_DAYS), now - datetime.timedelta(minutes=WAIT_MIN)
    tok = login()
    clients = [c for c in pages(tok, 'clients', start) if start <= when(c.get('created_at')) <= ready]
    subs = pages(tok, 'subscriptions', start - datetime.timedelta(days=1))
    by = {}
    for s in subs:
        by.setdefault(str(s.get('client_id')), []).append(s)
    rows, n_paid, n_test, n_nophone, n_junk = [], 0, 0, 0, 0
    try:
        gbm = gb_state(KEEP_DAYS + GB_DAYS + 1)
    except Exception as ex:
        print('gallabox state unavailable:', type(ex).__name__); gbm = None
    n_gb = {}
    gsrc = {}
    for c in sorted(clients, key=lambda c: when(c.get('created_at')), reverse=True):
        if is_test(c):
            n_test += 1; continue
        mine = by.get(str(c.get('_id')), [])
        if any(s.get('payment_status') == 'Paid' for s in mine):
            n_paid += 1; continue
        ph = digits(c.get('mobile_number'))
        if len(ph) < 8:
            n_nophone += 1; continue
        if J.is_junk(c.get('full_name') or c.get('first_name'), ph):   # fake name or number → never on the staff list
            n_junk += 1; continue
        pi = c.get('personal_info') or {}
        fn = first_name(c)
        # gender missing on many new accounts → waitlist by phone, then the first name (gender.py, Samer 02/12)
        g, src = G.resolve(c, fn)
        gsrc[src] = gsrc.get(src, 0) + 1
        female = g == 'F'
        unpaid = [s for s in mine if s.get('payment_status') != 'Paid']
        if unpaid:
            s = max(unpaid, key=lambda s: when(s.get('created_at')))
            months = s.get('duration_months')
            status = f"وصل للدفع ولم يكمل ({s.get('payment_status')})" + (f' — باقة {months} شهور' if months else '')
            ref = when(s.get('created_at'))
        else:
            status = 'سوّى حساب فقط — لم يصل لصفحة الدفع'
            ref = when(c.get('created_at'))
        gb = gb_label(gbm, ph, ref - datetime.timedelta(days=GB_DAYS)) if gbm is not None else ''
        n_gb[gb_kind(gb)] = n_gb.get(gb_kind(gb), 0) + 1
        notes = []
        if not g:
            notes.append('⚠️ الجنس غير معروف — تأكد قبل الإرسال (الرسالة بصيغة المذكر)')
        signed = when(c.get('created_at')).astimezone(KW).strftime('%d/%m %H:%M')
        country = pi.get('country_of_residence') or ''
        rows.append([c.get('full_name') or fn, 'https://wa.me/' + ph, ph, c.get('email') or '',
                     COUNTRY.get(str(country).strip().upper(), country), signed, status,
                     (MSG_F if female else MSG_M).format(fn=fn), ' · '.join(notes), gb])
    stamp = now.astimezone(KW).strftime('%d/%m %H:%M')
    head = ['الاسم', 'رابط واتساب', 'الرقم', 'الإيميل', 'الدولة', 'وقت التسجيل', 'الحالة', 'الرسالة الجاهزة',
            f'ملاحظات (آخر تحديث {stamp})', 'جالابوكس']
    if not rows:
        rows = [['لا يوجد أحد حالياً', '', '', '', '', '', '', 'لا يوجد أحد لم يكمل الدفع الآن — افتح الرابط لاحقاً', '', '']]
    print(f'accounts in window: {len(clients)} · paid: {n_paid} · test/deleted: {n_test} · no phone: {n_nophone} · fake: {n_junk} · on the list: {len(rows) if rows[0][2] else 0}')
    print('gender from: ' + ' · '.join(f'{k}: {v}' for k, v in sorted(gsrc.items())))
    print('gallabox: replied %d · sent %d · none %d' % (n_gb.get(GB_REPLIED, 0), n_gb.get(GB_SENT, 0), n_gb.get(GB_NONE, 0)))
    if DRY:
        print('dry run: nothing uploaded'); return 0
    spec = {'name': TAB, 'rows': [head] + rows, 'widths': [20, 28, 15, 26, 10, 12, 30, 70, 36, 24]}
    body = json.dumps({'target': 'paylist', 'sheets': [spec]}, ensure_ascii=False).encode('utf-8')
    q = urllib.parse.urlencode({'key': os.environ['GATEWAY_KEY'], 'mode': 'upload'})
    st, txt = http(os.environ['GATEWAY_URL'] + '?' + q, body, {'Content-Type': 'application/json'}, timeout=180)
    j = json.loads(txt) if txt.strip().startswith('{') else {'error': 'non-json answer'}
    if j.get('error'):
        print('upload failed'); return 1
    print('upload ok')
    # «مواعيد» tab colours + «باقي (يوم)» (AlMarzooq's hourly refreshStatus, now in the gateway since 07/12/2026)
    try:
        q = urllib.parse.urlencode({'key': os.environ['GATEWAY_KEY'], 'mode': 'mawaeed_refresh'})
        st, txt = http(os.environ['GATEWAY_URL'] + '?' + q, timeout=120)
        print('mawaeed refresh ' + ('ok' if '"ok":true' in txt.replace(' ', '') else 'failed'))
    except Exception as ex:
        print('mawaeed refresh failed:', type(ex).__name__)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as ex:
        print('error:', type(ex).__name__)          # type only — the log is public
        sys.exit(1)
