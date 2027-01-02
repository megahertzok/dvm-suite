#!/usr/bin/env python3
"""End-to-end test against the real dvmfne and dvmhost programs (no radio).

  python3 tests/test_live.py /path/to/folder/with/dvmfne-and-dvmhost
"""
import base64, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request, http.cookiejar
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
bindir, T = os.path.abspath(sys.argv[1]), tempfile.mkdtemp()
PORT, PW, n = 18443, 'correct horse battery', 0


def start(sub='a'):
    d = os.path.join(T, sub)
    p = subprocess.Popen([sys.executable, os.path.join(here, 'dvm_manager.py'), '--conf', d + '/etc', '--logs', d + '/log', '--run', d + '/run', '--bin', bindir,
                          '--http', '--listen', '127.0.0.1', '--port', str(PORT), '--services', 'process'], stdout=open(d + '.out', 'a'), stderr=subprocess.STDOUT)
    for _ in range(50):
        time.sleep(0.2)
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/' % PORT); break
        except OSError:
            pass
    return p


jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def api(path, hdr=True, **d):
    q = urllib.request.Request('http://127.0.0.1:%d/api/%s' % (PORT, path), data=json.dumps(d).encode())
    if hdr:
        q.add_header('X-DVM', '1')
    try:
        return json.loads(op.open(q).read())
    except urllib.error.HTTPError as e:
        return dict(json.loads(e.read()), code=e.code)


def ok(name, cond, info=''):
    global n
    n += 1
    print('%s %s' % ('ok  ' if cond else 'FAIL', name), '' if cond else info)
    if not cond:
        raise SystemExit(1)


def until(fn, secs=20):
    end = time.time() + secs
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(0.5)


def chain():
    return {c['id']: c for c in api('overview')['chain']}


def disk(sub, needle):
    hits = []
    for root, _, fs in os.walk(os.path.join(T, sub)):
        if os.path.basename(root) == 'run':
            continue
        hits += [f for f in fs if needle.lower().encode() in open(os.path.join(root, f), 'rb').read().lower()]
    return hits


cookie_on = lambda: [setattr(c, 'secure', False) for c in jar]
p = start()
try:
    ok('needs sign-in', api('overview')['code'] == 401)
    ok('cross-site request refused', api('hello', hdr=False)['code'] == 403)
    ok('wrong setup code refused', 'error' in api('claim', code='NOPE', password=PW))
    code = open(T + '/a/etc/setup-code').read()
    ok('claim', api('claim', code=code, password=PW) == {})
    ok('second claim refused', 'error' in api('claim', code=code, password=PW))
    ok('license must be accepted', 'terms' in api('setup', role='both', channel=dict(tx=440.1)).get('error', ''))
    ok('700 MHz refused', 'outside' in api('setup', role='both', license=True, channel=dict(tx=770.0)).get('error', ''))
    r = api('setup', role='both', license=True, name='BENCH', channel=dict(tx=441.0125, nac='293', nomodem=True))
    ok('setup', r == {}, r)
    ok('real dvmhost logs in to real dvmfne', until(lambda: chain().get('link', {}).get('state') == 'ok'), chain())
    c = chain()
    u = api('updates')
    ok('updates page has no board to flash', u['firmware'] is None and u['dvm']['update'] is False, u)
    ok('flashing needs a board', 'no hotspot board' in api('firmware').get('error', ''))
    ok('only known jobs run', api('job/start', job='install; id').get('code') == 400 and api('job/start', job='firmware').get('code') == 400)
    ok('FNE reports healthy', until(lambda: chain()['fne']['state'] == 'ok'), c['fne'])
    m = until(lambda: api('overview').get('modem'))
    ok('dvmhost is on the frequency asked for', (m['txFrequency'], m['rxFrequency']) == (441012500, 441012500), m)
    ok('chain says no keys yet', c['kmf']['state'] == 'fail' and 'AES' in c['kmf']['detail'], c['kmf'])

    k = api('keys/add', kind='TEK', name='Bench voice', kid=0x0123, sln=1)
    ok('voice key made', len(k['key']) == 64, k)
    ok('wrong password blocks new radio', 'Wrong' in api('radios/new', rid=48207, password='x')['error'])
    s = api('radios/new', rid=48207, alias='Test APX', password=PW)
    ok('add radio gives a load sheet', len(s['key']) == 64 and s['sln'] == 61440 and s['rid'] == 48207, s)
    s2 = api('radios/new', rid=48208, alias='Two', password=PW)
    ok('each radio gets its own UKEK', s2['key'] != s['key'] and s2['kid'] != s['kid'])
    rr = {x['rid']: x for x in api('radios')['radios']}
    ok('radio is ready', rr[48207]['ready'], rr[48207])
    log = until(lambda: [x for x in api('log', src='fne')['rows'] if 'TEK=1, UKEK=2' in x['text']])
    ok('real dvmfne opened the key file and counted the keys', log)
    ok('dvmfne sees UKEK by radio ID', [x for x in api('log', src='fne')['rows'] if 'UKEK RSI: 48207' in x['text']])
    st = until(lambda: (lambda x: x if x['ridTotalEntries'] == 2 and x['cryptoKeyTotalEntries'] == 1 else None)(api('network')['stats']))
    ok('dvmfne loaded the radio list', st, api('network')['stats'])

    for what, sec in (('voice key', k['key']), ('UKEK', s['key'])):
        ok('%s is nowhere on disk in the clear' % what, not disk('a', sec), disk('a', sec))
    live = open(T + '/a/run/fne-config.yml').read()
    filepw = re.search(r'crypto_container:.*?\n\s+password: "?(\w+)', live, re.S).group(1)
    ok('key file password is nowhere on disk', len(filepw) == 64 and not disk('a', filepw), disk('a', filepw))
    for f in ('key_container.ekc', 'fne-config.yml', 'vault.json', 'config.yml'):
        ok(f + ' is private', os.stat(T + '/a/etc/' + f).st_mode & 0o77 == 0)

    r = api('tg/save', tgid=100, name='Ops', alias='Bench', strapping=1)
    ok('talkgroup saved', r == {}, r)
    ok('talkgroup in dvmfne', any(t['source']['tgid'] == 100 and t['config']['strapping'] == 1 for t in api('network')['tgs']))
    r = api('radios/command', rid=48207, command='check'); ok('radio check sent', 'error' not in r, r)

    for w in ('host', 'fne'):
        items = [i for i in api('settings', which=w)['items'] if i['kind'] != 'section']
        ok('%s settings form: %d settings' % (w, len(items)), len(items) > 90)
        b4 = open(T + '/a/etc/' + ('config.yml' if w == 'host' else 'fne-config.yml')).read()
        sys.path.insert(0, here)
        from dvmm import yamlform
        same = yamlform.set_many(b4, {i['path']: i['value'] for i in items})
        ok('%s settings survive a round trip' % w, [(i['path'], i.get('value')) for i in yamlform.parse(same)] == [(i['path'], i.get('value')) for i in yamlform.parse(b4)])
    ok('bad type refused', 'whole number' in api('settings/save', which='host', changes={'network.port': 'zz!'})['error'])
    ok('key file password cannot be set by hand', 'error' in api('settings/save', which='fne', changes={'master.crypto_container.password': 'x'}))
    r = api('channel/save', mode='link', tx=449.5, rx=444.5, nac='F7E', nomodem=True, rxTuning=-200, txTuning=-250, power=50)
    ok('through-a-repeater channel saved', r == {}, r)
    m = until(lambda: (lambda o: o if o and o['txFrequency'] == 449500000 else None)(api('overview').get('modem')))
    ok('dvmhost transmits on the input and listens on the output', m and abs(m['rxFrequency'] - 444500000) < 2, m)
    ok('channel reads back', (lambda c: (c['mode'], c['tx'], c['rx'], c['nac'], c['rxTuning'], c['power']) == ('link', 449.5, 444.5, 'F7E', -200, 50))(api('channel')), api('channel'))
    ok('path tricks refused', 'error' in api('files/get', name='../etc/manager.json') and 'error' in api('files/get', name='manager.json'))

    exp = api('keys/export', password=PW, filePassword='export-pass')['file']
    ok('import with wrong password refused', 'Wrong password' in api('keys/import', password=PW, file=exp, filePassword='nope1234')['error'])
    ok('export then import', api('keys/import', password=PW, file=exp, filePassword='export-pass') == {'count': 3})
    sys.path.insert(0, HERE) if 'HERE' in globals() else sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from dvmm import ekc
    def tail(n):
        real, out = os.urandom, []
        ekc.os.urandom = lambda k: b'>' * k if k < 16 else real(k)
        try:
            r = ekc.empty(); ekc.add(r, 'TEK', 'N' * n, 1, 1, '11' * 32); d = ekc.dumps(r, 'pw')
        finally:
            ekc.os.urandom = real
        return d
    import base64, gzip, hashlib, re as _re
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    def plain(d):
        x = gzip.decompress(d[4:]); g = lambda t: _re.search(t, x).group(1)
        key = hashlib.pbkdf2_hmac('sha512', b'pw', base64.b64decode(g(rb'<Salt>(.*?)</Salt>')), int(g(rb'<IterationCount>(\d+)')), 32); b = base64.b64decode(g(rb'<CipherValue>(.*?)<'))
        c = Cipher(algorithms.AES(key), modes.CBC(b[:16])).decryptor(); return c.update(b[16:]) + c.finalize()
    ok('the FNE can read the key file whatever the filler', all(p[:p.rindex(b'>') + 1].endswith(b'</InnerContainer>') for p in (plain(tail(n)) for n in range(16))))
    ok('retire a lost radio', api('radios/retire', rid=48208) == {} and not {x['rid']: x for x in api('radios')['radios']}[48208]['enabled'])
    ok('its UKEK is gone', [x['rsi'] for x in api('keys')['keys'] if x['kind'] == 'UKEK'] == [48207])
    bk = api('backup', password=PW)['file']
    raw = base64.b64decode(bk)
    join = api('network/join', address='fne.example.net')['code']
    NEW = 'a different password'
    ok('password change', api('password', password=PW, new=NEW) == {})

    # power cut: RAM is gone, only the card is left
    p.terminate(); p.wait(); shutil.rmtree(T + '/a/run'); jar.clear(); p = start()
    time.sleep(3)
    live = open(T + '/a/run/fne-config.yml').read()
    ok('after a power cut the keys stay locked', filepw not in live)
    ok('old password refused', 'Wrong' in api('login', password=PW)['error'])
    ok('FNE still runs for voice while locked', len(subprocess.run(['pgrep', '-f', T + '/a/run/fne-config.yml'], capture_output=True).stdout.split()) >= 1)
    ok('signing in', api('login', password=NEW) == {})
    ok('signing in unlocks the KMF', until(lambda: chain().get('kmf', {}).get('state') == 'ok'), chain().get('kmf'))
    ok('same UKEK still there', api('radios/sheet', rid=48207, password=NEW)['key'] == s['key'])
    p.terminate(); p.wait(); jar.clear()

    # move the FNE to another machine
    p = start('b')
    api('claim', code=open(T + '/b/etc/setup-code').read(), password='server password')
    ok('restore needs the old password', 'not the sign-in password' in api('restore', password='server password', file=bk, parts=['fne'], filePassword='zzz')['error'])
    r = api('restore', password='server password', file=bk, parts=['fne'], filePassword=PW); ok('FNE moves to a new machine', r == {}, r)
    ok('new machine opens the keys', until(lambda: chain().get('kmf', {}).get('state') == 'ok'), chain())
    ok('and has the same UKEK', api('radios/sheet', rid=48207, password='server password')['key'] == s['key'])
    p.terminate(); p.wait(); jar.clear()
    p = start('c')
    api('claim', code=open(T + '/c/etc/setup-code').read(), password='site password 1')
    ok('bad join code refused', 'join code' in api('setup', role='host', license=True, join='DVM1.zzz', channel=dict(tx=441.0)).get('error', ''))
    r = api('setup', role='host', license=True, join=join, channel=dict(tx=441.0, nomodem=True)); ok('site-only machine joins a remote FNE', r == {}, r)
    ok('site-only machine holds no keys', not os.path.exists(T + '/c/etc/key_container.ekc'))
    print('\n%d checks passed' % n)
finally:
    p.terminate(); p.wait()
    for f in os.listdir(T):
        if f.endswith('.out') and 'Traceback' in open(os.path.join(T, f)).read():
            print(open(os.path.join(T, f)).read()[-3000:])
    if '--keep' in sys.argv:
        print(T)
    else:
        shutil.rmtree(T)
