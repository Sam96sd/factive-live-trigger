"""
Fake / junk names and numbers — the SAME rules as factive-daily-cloud/run_daily.py is_junk() (copied 10/12/2026,
Samer: «أريد ألا تصل أسماء أو أرقام وهمية لهم في أي مكان»). If you change one, change both.
is_junk(name, digits) → '' when real, else the reason.
"""
import re

JUNK_NAMES = re.compile(r'^(test|tst|testing|تست|تيست|تجربة|تجريب|consent audit|ta|ff|fhh|gscz|fgyy|fdesd|aaaa+|djdj|asdf|qwer|xxx+|zzz+|\.+|-+|null|none|the|and|a|an|hi|hello|ok|yes|no|name|اسم|صالون)$', re.I)
JUNK_CONTAINS = ('almarzouq', 'al marzouq', 'almarzooq', 'المرزوق', 'consent', 'test')


def is_junk(name, d):
    if len(d) < 10 or len(d) > 13:
        return 'رقم غير صالح'
    if re.search(r'(\d)\1{6,}', d):
        return 'رقم مكرر'
    n = (name or '').strip()
    if not n or JUNK_NAMES.match(n) or (len(n) <= 2 and re.fullmatch(r'[A-Za-z]+', n)):
        return 'اسم تجريبي'
    low = n.lower()
    if any(k in low for k in JUNK_CONTAINS):
        return 'اسم تجريبي'
    words = n.split()
    # Latin keyboard mash: a word with no vowel at all (Gscz, Fhh, Fgyy) or the whole name unpronounceable
    if all(re.fullmatch(r'[A-Za-z]+', w) for w in words) and any(not re.search(r'[aeiouyAEIOUY]', w) for w in words):
        return 'اسم غير منطوق'
    # Arabic mash: one letter repeated 3+ times (ااا, نننننن) or a word made of a single repeated letter
    if re.search(r'([\u0600-\u06FF])\1{2,}', n) or any(len(set(w)) == 1 and len(w) >= 2 for w in words if re.fullmatch(r'[\u0600-\u06FF]+', w)):
        return 'اسم غير منطوق'
    return None
