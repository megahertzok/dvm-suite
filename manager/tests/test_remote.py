#!/usr/bin/env python3
"""Applications one at a time, and the public address: what it refuses, passkeys, and that no secret gets out.

  python3 tests/test_remote.py /folder/with/dvm-programs
"""
import base64, hashlib, json, os, re, struct, subprocess, sys, tempfile, time, urllib.error, urllib.request
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN, T, PORT, PW, HOST = os.path.abspath(sys.argv[1]), tempfile.mkdtemp(), 18453, 'correct horse battery', 'radio.example.com'
p = subprocess.Popen([sys.executable, here + '/dvm_manager.py', '--conf', T + '/etc', '--logs', T + '/log', '--run', T + '/run', '--bin', BIN, '--http', '--listen', '127.0.0.1',
                      '--port', str(PORT), '--services', 'process'], stdout=open(T + '/out', 'w'), stderr=subprocess.STDOUT)
jar = {False: '', True: ''}
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def call(path, pub=False, vhost=HOST, hdr=None, cookie=None, **d):
    q = urllib.request.Request('http://127.0.0.1:%d/%s' % (PORT + 2 if pub else PORT, path if path.startswith(('n/', 'api/')) else 'api/' + path), data=json.dumps(d).encode(), headers={'X-DVM': '1', 'Cookie': cookie if cookie is not None else jar[pub], **({'Host': vhost} if pub else {}), **(hdr or {})})
    try:
        r = urllib.request.urlopen(q); code, raw = 200, r.read()
        if r.headers.get('Set-Cookie') and cookie is None:
            jar[pub] = r.headers['Set-Cookie'].split(';')[0]; jar['flags'] = r.headers['Set-Cookie']
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    try:
        return dict(json.loads(raw), code=code)
    except ValueError:
        return dict(code=code)


def ok(name, cond, info=''):
    print('%s %s' % ('ok  ' if cond else 'FAIL', name), '' if cond else info, flush=True)
    if not cond:
        p.terminate(); print(open(T + '/out').read()[-2000:]); raise SystemExit(1)


class Phone:
    """A pretend authenticator."""
    def __init__(self):
        self.key, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0

    def client(self, kind, ch, origin):
        return json.dumps(dict(type=kind, challenge=ch, origin=origin)).encode()

    def data(self, flags, host=HOST):
        self.count += 1
        return hashlib.sha256(host.encode()).digest() + bytes([flags]) + struct.pack('>I', self.count)

    def enroll(self, token, name='Phone', origin='https://' + HOST):
        o = call('passkey/options', True, token=token)
        if 'challenge' not in o:
            return o
        n = self.key.public_key().public_numbers()
        cose = b'\xa5\x01\x02\x03\x26\x20\x01\x21\x58\x20' + n.x.to_bytes(32, 'big') + b'\x22\x58\x20' + n.y.to_bytes(32, 'big')
        data = self.data(0x45) + b'\0' * 16 + struct.pack('>H', 16) + self.id + cose
        att = b'\xa3\x63fmt\x64none\x67attStmt\xa0\x68authData\x58' + bytes([len(data)]) + data
        return call('passkey/register', True, token=token, name=name, client=b64(self.client('webauthn.create', o['challenge'], origin)), attestation=b64(att))

    def login(self, origin='https://' + HOST, flags=5, key=None, ch=None):
        ch = ch or call('passkey/options', True)['challenge']
        raw, data = self.client('webauthn.get', ch, origin), self.data(flags)
        self.last = dict(id=b64(self.id), client=b64(raw), auth=b64(data), signature=b64((key or self.key).sign(data + hashlib.sha256(raw).digest(), ec.ECDSA(hashes.SHA256()))))
        return call('passkey/login', True, **self.last)


try:
    for _ in range(50):
        time.sleep(0.2)
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/' % PORT); break
        except OSError:
            pass
    # ---- applications, one at a time
    call('claim', code=open(T + '/etc/setup-code').read(), password=PW)
    o = call('overview')
    ok('the page works with nothing installed', o['code'] == 200 and not o['chain'] and not o['audit'], o)
    ok('key management needs the FNE first', 'DVM-FNE' in call('app/add', app='ekc').get('error', ''))
    r = call('app/add', app='fne', name='BENCH', license=True, ekc=False)
    ok('add DVM-FNE alone, with no key management', r['code'] == 200, r)
    o = call('overview')
    ok('no key checks without it', call('system')['ekc'] is False and not {'kmf', 'rekey'} & {c['id'] for c in o['chain']}, o['chain'])
    r = call('app/add', app='host', license=True, channel=dict(mode='bench', board='air', tx='441.0125', nac='293', port='/dev/ttyAMA0', nomodem=True))
    ok('add DVM-Host next to it', r['code'] == 200, r)
    for _ in range(40):
        time.sleep(0.5); c = {x['id']: x['state'] for x in call('overview')['chain']}
        if c.get('link') == 'ok':
            break
    ok('it logs in to the DVM-FNE here by itself', c.get('link') == 'ok', c)
    ok('adding it twice is refused', 'already' in call('app/add', app='host', license=True).get('error', ''))
    ok('add DVM-EKC', call('app/add', app='ekc')['code'] == 200 and call('system')['ekc'] is True)
    k = call('keys/add', kind='TEK', name='Bench', kid=0x123, sln=1); ok('make a voice key', 'key' in k, k); k = k['key']
    s = call('radios/new', rid=48207, alias='Test', password=PW)
    ok('keys and radios work', len(s['key']) == 64)
    ok('remove DVM-EKC, and the keys stay', call('app/remove', app='ekc')['code'] == 200 and call('system')['ekc'] is False and call('app/add', app='ekc')['code'] == 200 and [call('keys/reveal', kind='TEK', index=x['index'], password=PW).get('key') for x in call('keys')['keys'] if x['kind'] == 'TEK'] == [k])
    ok('remove DVM-Host', call('app/remove', app='host')['code'] == 200 and call('hello')['role'] == 'fne')
    ok('and add it back with its settings', call('app/add', app='host', license=True, channel=dict(mode='bench', board='air', tx='441.0125', nac='293', port='/dev/ttyAMA0', nomodem=True))['code'] == 200 and call('hello')['role'] == 'both')

    # ---- turning remote access on
    ok('the public port answers nothing while it is off', call('hello', True)['code'] == 404)
    ok('a passkey needs the address first', 'address' in call('passkeys/link', password=PW).get('error', ''))
    ok('it asks for the password', 'Wrong' in call('remote/save', host=HOST, token='x', password='no')['error'])
    r = call('remote/save', host=HOST, token='hello', password=PW)
    ok('and a real token', 'eyJ' in r.get('error', ''), r)
    tok = 'eyJ' + 'a' * 120
    ok('the whole Cloudflare command works', call('remote/save', host='https://%s/' % HOST, token='sudo cloudflared service install ' + tok, password=PW)['code'] == 200)
    r = call('remote')
    ok('address saved, token never shown', r['host'] == HOST and r['saved'] and tok not in json.dumps(r), r)

    # ---- the public address, signed out
    h = call('hello', True)
    ok('it answers at its own name', h['code'] == 200 and h['public'] and not h['signedin'], h)
    ok('and no other', call('hello', True, vhost='evil.example')['code'] == 404)
    ok('no cross-site requests', call('hello', True, hdr={'X-DVM': ''})['code'] in (403, 404))
    ok('no access tokens', call('overview', True, hdr={'Authorization': 'Bearer x'})['code'] == 404)
    ok('no password sign-in', 'own network' in call('login', True, password=PW).get('error', ''))
    ok('nothing without signing in', call('overview', True)['code'] == 401 and call('n/0123456789ab/api/overview', True)['code'] == 401)
    ok('a sign-in from home does not work there', call('overview', True, cookie=jar[False])['code'] == 401)

    # ---- passkeys
    link = call('passkeys/link', password=PW)['link']; t = link.split('#enroll=')[1]
    ok('the link is for the public address', link.startswith('https://%s/#enroll=' % HOST))
    a, b = Phone(), Phone()
    ok('a made-up link is refused', 'expired' in a.enroll('nope').get('error', ''))
    ok('another site cannot use it', 'error' in a.enroll(t, origin='https://evil.example'))
    ok('save a passkey', a.enroll(t, 'My phone')['code'] == 200)
    ok('the link works once', 'error' in b.enroll(t))
    ok('an unknown passkey is refused', 'does not know' in b.login()['error'])
    ok('a wrong signature is refused', 'signature' in a.login(key=b.key)['error'])
    ok('another site is refused', 'error' in a.login(origin='https://evil.example'))
    ok('it must check who you are', 'confirm' in a.login(flags=1)['error'])
    ok('sign in with it', a.login()['code'] == 200 and 'Secure' in jar['flags'] and 'HttpOnly' in jar['flags'] and 'Strict' in jar['flags'])
    ok('a copied reply is refused', 'error' in call('passkey/login', True, cookie='', **a.last))
    ok('now the pages work', call('overview', True)['code'] == 200 and call('hello', True)['signedin'])
    ok('but not at home with that sign-in', call('overview', cookie=jar[True])['code'] == 401)

    # ---- nothing secret goes through the tunnel
    src = open(here + '/dvm_manager.py').read()
    asks = set(re.findall(r"'([a-z/]+)':", src[src.index('        S = {'):].split('\n        }')[0]))
    local = set(re.findall(r"'([a-z/]+)'", src[src.index('LOCAL_ONLY = {'):src.index('def hash_pw')]))
    ok('everything that asks for the password is refused there', asks and asks <= local, asks - local)
    ok('and so it answers', all('own network' in call(n, True, password=PW).get('error', '') for n in local))
    conf = open(T + '/etc/fne-config.yml').read() + open(T + '/etc/config.yml').read()
    secrets = {x for x in re.findall(r'(?im)^\s*(?:password|presharedkey|secret)\s*:\s*"?([^"\s#]{6,})', conf) if 'SEALED' not in x} | {k, s['key'], tok}
    secrets |= {v for x in re.findall(r'[0-9A-Fa-f]{32,}', open(T + '/etc/manager.json').read()) for v in [x]}
    reads = ['overview', 'center', 'remote', 'rekeys', 'log', 'channel', 'keys', 'radios', 'network', 'files', 'help', 'report', 'system', 'updates', 'strip', 'control', 'unknown', 'peers', 'feeds', 'hub', 'link', 'hello']
    out = {n: json.dumps(call(n, True)) for n in reads} | {'settings ' + w: json.dumps(call('settings', True, which=w)) for w in ('fne', 'host')} | {'extra ' + w: json.dumps(call('extra', True, which=w)) for w in ('bridge', 'patch')}
    leaks = [(n, x[:6]) for n, v in out.items() for x in secrets if x.lower() in v.lower()]
    ok('no key, password or token in any page there (%d checked against %d)' % (len(out), len(secrets)), not leaks and len(secrets) > 5, leaks)
    ok('a saved setting still works there', call('network/kmf', True, rsi=9999999, warmStart=True, changeover=True, enable=True)['code'] == 200)

    # ---- taking it away
    pid = call('remote')['passkeys'][0]
    ok('it is listed by name', pid['name'] == 'My phone' and pid['used'])
    ok('removing it signs that device out', call('passkeys/remove', id=pid['id'])['code'] == 200 and call('overview', True)['code'] == 401 and 'error' in a.login())
    ok('turn it off', call('remote/off', password=PW)['code'] == 200 and call('hello', True)['code'] == 404)
    print('remote ok')
finally:
    p.terminate()
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        p.kill()
