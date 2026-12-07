"""Read-only: paylist.pages() with the API key vs the admin login. Prints counts only (public repo)."""
import os, json, datetime
import paylist as P
SENS = ('activity_info', 'fcm_tokens', 'image_url', 'student_card_url', 'student_proof_urls')
def strip(x):
    if isinstance(x, dict): return {k: strip(v) for k, v in x.items() if k not in SENS}
    if isinstance(x, list): return [strip(v) for v in x]
    return x
since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
key = os.environ.pop('FACTIVE_API_KEY')
for path in ('clients', 'subscriptions'):
    os.environ.pop('FACTIVE_API_KEY', None); P._FB['tok'] = None
    a = P.pages(P.login(), path, since)
    os.environ['FACTIVE_API_KEY'] = key
    t = P.login(); b = P.pages(t, path, since)
    am = {x.get('_id'): json.dumps(strip(x), sort_keys=True) for x in a}; bm = {x.get('_id'): json.dumps(strip(x), sort_keys=True) for x in b}
    common = am.keys() & bm.keys()
    print(f"{path}: password {len(a)} | key {len(b)} | common ids {len(common)} | identical (ignoring hidden sensitive fields) {sum(am[i] == bm[i] for i in common)} | used key {t == P.KEY_TOKEN and not P._FB['tok']}")
