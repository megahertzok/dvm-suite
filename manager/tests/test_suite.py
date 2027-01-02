#!/usr/bin/env python3
"""Suite, installs, rekey over IP, commands, bridge, patch, calibration, feeds and tokens,
against the real DVM programs. Needs root for the FNE's tunnel. No radio.

  python3 tests/test_suite.py /folder/with/dvm-programs [/path/to/compiled/radio]
"""
import base64, hashlib, http.cookiejar, json, os, re, shutil, socket, ssl, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, here)
from dvmm import control, hub as H                                # noqa: E402
BIN, T, PW, n = os.path.abspath(sys.argv[1]), tempfile.mkdtemp(), 'correct horse battery', 0
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
procs = []


def start(name, port):
    d = os.path.join(T, name)
    os.makedirs(d, exist_ok=True)
    p = subprocess.Popen([sys.executable, here + '/dvm_manager.py', '--conf', d + '/etc', '--logs', d + '/log', '--run', d + '/run', '--bin', d + '/bin', '--listen', '127.0.0.1',
                          '--port', str(port), '--services', 'process'], stdout=open(d + '/out', 'a'), stderr=subprocess.STDOUT, env=dict(os.environ, DVM_TEST_BIN=BIN))
    procs.append(p)
    until(lambda: get(port, '/')[0] == 200)
    return p


jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), urllib.request.HTTPSHandler(context=CTX), urllib.request.ProxyHandler({}))


def get(port, path, tok=None):
    q = urllib.request.Request('https://127.0.0.1:%d%s' % (port, path), headers={'Authorization': 'Bearer ' + tok} if tok else {})
    try:
        r = op.open(q, timeout=60); return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        return 0, str(e).encode()


def api(path, port=18601, pre='/api/', tok=None, **d):
    q = urllib.request.Request('https://127.0.0.1:%d%s%s' % (port, pre, path), json.dumps(d).encode(), {'X-DVM': '1', **({'Authorization': 'Bearer ' + tok} if tok else {})})
    try:
        return json.loads(op.open(q, timeout=90).read())
    except urllib.error.HTTPError as e:
        return dict(json.loads(e.read()), code=e.code)


def until(fn, secs=30):
    end = time.time() + secs
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(0.4)


def ok(name, cond, info=''):
    global n
    n += 1
    print('%s %s' % ('ok  ' if cond else 'FAIL', name), '' if cond else str(info)[:900])
    if not cond:
        raise SystemExit(1)


def broker(got):
    s = socket.create_server(('127.0.0.1', 18830))

    def one(c):
        buf = b''
        while True:
            x = c.recv(65536)
            if not x:
                return
            buf += x
            while len(buf) > 1:
                ln, i, m = 0, 1, 1
                while True:
                    ln += (buf[i] & 127) * m; m *= 128; i += 1
                    if not buf[i - 1] & 128:
                        break
                if len(buf) < i + ln:
                    break
                k, body, buf = buf[0], buf[i:i + ln], buf[i + ln:]
                if k == 0x10:
                    got.append(('CONNECT', body)); c.sendall(b'\x20\x02\x00\x00')
                elif k >> 4 == 3:
                    tl = body[0] << 8 | body[1]; got.append((body[2:2 + tl].decode(), body[2 + tl:].decode()))
                elif k == 0xC0:
                    c.sendall(b'\xd0\x00')
    while True:
        threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()


try:
    # ---- the suite, on a machine with nothing installed
    start('suite', 18601)
    api('claim', code=open(T + '/suite/etc/setup-code').read(), password=PW)
    ok('fresh machine has no DVM on it', api('system')['installed'] == [])
    ok('setup refuses until the programs are there', 'Install the programs first' in api('setup', role='fne', license=True)['error'])
    ok('suite is off by default', get(18601, '/get/' + 'SUITE1.' + 'a' * 60)[0] == 404 and api('hub/invite', address='127.0.0.1').get('code') == 400)
    ok('turning it on asks for the password', 'Wrong' in api('hub/enable', on=True, password='x')['error'])
    ok('suite on', api('hub/enable', on=True, password=PW) == {})
    inv = api('hub/invite', address='127.0.0.1')
    ok('add a machine gives one command', inv['command'].startswith('curl ') and '--pinnedpubkey' in inv['command'], inv)
    cmd = inv['command'].split(' | ')[0]
    sh = subprocess.run(cmd + ' --noproxy 127.0.0.1', shell=True, capture_output=True, text=True)
    ok('the command downloads the installer from the suite', 'DVM_END' in sh.stdout and subprocess.run(['bash', '-n'], input=sh.stdout, text=True).returncode == 0, sh.stderr)
    bad = re.sub(r'sha256//.{6}', 'sha256//AAAAAA', cmd)
    ok('it refuses an impostor', subprocess.run(bad + ' --noproxy 127.0.0.1', shell=True, capture_output=True).returncode == 90)
    d = tempfile.mkdtemp(); blob = sh.stdout.split("DVM_END'\n")[1].split('\nDVM_END')[0]
    subprocess.run(['tar', '-xz', '-C', d], input=base64.b64decode(blob)); ok('and it carries the whole manager', os.path.exists(d + '/install.sh') and os.path.exists(d + '/dvm-job') and os.path.exists(d + '/static/index.html')); shutil.rmtree(d)

    # ---- a new machine joins before anything is installed on it
    os.makedirs(T + '/pi/etc'); open(T + '/pi/etc/suite-code', 'w').write(inv['code'])
    start('pi', 18602)
    node = until(lambda: [x for x in api('hub')['nodes'] if x['online']])
    ok('new machine shows up in the suite', node and node[0]['info']['installed'] == [] and not node[0]['info']['claimed'], node)
    N = '/n/%s/api/' % node[0]['id']
    try:
        H.post('https://127.0.0.1:18601', H.parse(inv['code'])['f'], '/hub/join', dict(t=H.parse(inv['code'])['t'])); again = True
    except H.Denied:
        again = False
    ok('a code works once', not again and get(18601, '/get/' + inv['code'])[0] == 404)
    try:
        H.post('https://127.0.0.1:18601', '0' * 64, '/hub/poll', {}); fooled = True
    except H.Denied as e:
        fooled = 'not your DVM Center' not in str(e)
    ok('a machine will not talk to an impostor suite', not fooled)
    ok('a stranger cannot pose as a machine', api('poll', pre='/hub/', id=node[0]['id'], token='nope')['code'] == 403)
    keep = list(jar); jar.clear()
    ok('a stranger cannot reach a machine through the suite', api('overview', pre=N).get('suite') is True)
    ok('a stranger still needs the setup code at the machine itself', 'setup code' in api('claim', port=18602, code='NOPE', password=PW)['error'])
    jar.clear(); api('login', password=PW)
    ok('the machine still wants its own password', api('hello', pre=N)['claimed'] is False and api('overview', pre=N)['code'] == 401)
    ok('set its password from the suite', api('claim', pre=N, password='pi password 1') == {})

    # ---- whole install from the suite
    ok('install from the suite', api('install', pre=N, want=['fne', 'host'], plan=dict(board='v24', fne=True)) == {})
    ok('progress can be followed', until(lambda: api('job', pre=N, job='install')['ok']))
    ok('unknown jobs refused', api('job/start', pre=N, job='install; rm')['error'] == 'Unknown job.')
    r = api('setup', pre=N, role='both', license=True, name='PI', channel=dict(board='v24', tx=453.1, rx=458.1, nac='293', port='/dev/ttyACM9', nomodem=True)); ok('set up a V.24 station from the suite', r == {}, r)
    cfg = open(T + '/pi/etc/config.yml').read()
    ok('dvmhost config is V.24', 'mode: "dfsi"' in cfg or 'mode: dfsi' in cfg)
    ch = api('channel', pre=N); ok('channel reads back', (ch['board'], ch['mode'], ch['tx'], ch['rx']) == ('v24', 'repeater', 453.1, 458.1), ch)
    ok('both programs run', until(lambda: all(c['state'] == 'ok' for c in api('overview', pre=N)['chain'] if c['id'] in ('fne', 'svc', 'link'))), api('overview', pre=N).get('chain'))
    ok('suite sees them', until(lambda: [x for x in api('hub')['nodes'] if x['info'].get('services') == {'host': True, 'fne': True}]), api('hub'))
    ok('suite stores no password', b'pi password' not in b''.join(open(os.path.join(r, f), 'rb').read() for r, _, fs in os.walk(T + '/suite') for f in fs))

    # ---- deployment check
    rp = api('report', pre=N); tx = rp['text']
    ok('deployment check grades the setup', '[PASS] dvmfne running' in tx and '[FAIL]' in tx and 'AGENTS.md' in tx, rp)
    ids_ = {g['id'] for g in api('help', pre=N)['guides']}
    ok('every check points at a real guide', {r['guide'] for r in rp['rows']} <= ids_, ids_)
    ok('guide links in the page exist', set(re.findall(r":'([a-z-]+)'", re.search(r'const GUIDE=\{(.*?)\}', open(here + '/static/index.html').read()).group(1))) <= ids_)
    secrets_ = [v for v in re.findall(r'(?:password|presharedKey|restPassword): "?([0-9A-Za-z]{16,})', open(T + '/pi/run/fne-config.yml').read() + cfg)]
    ok('and gives away no secrets', secrets_ and not [x for x in secrets_ if x in tx] and '127.0.0.1' not in tx)

    # ---- feeds and tokens
    got, logs = [], []
    threading.Thread(target=broker, args=(got,), daemon=True).start()
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(('127.0.0.1', 18514))
    threading.Thread(target=lambda: [logs.append(u.recv(9000)) for _ in iter(int, 1)], daemon=True).start()
    r = api('feeds/save', pre=N, mqtt=dict(enable=True, host='127.0.0.1', port=18830, user='u', password='mqttpw', prefix='dvm'), syslog=dict(enable=True, host='127.0.0.1', port=18514)); ok('feeds saved', r == {}, r)
    ok('MQTT connects and says it is online', until(lambda: ('dvm/PI/online', 'online') in got), got[:3])
    ok('MQTT carries health', until(lambda: [g for g in got if g[0] == 'dvm/PI/health']))
    f = api('feeds', pre=N); ok('saved MQTT password is not shown', 'mqttpw' not in json.dumps(f) and f['mqtt']['has_password'], f)
    rd = api('tokens/add', pre=N, name='r', scope='read', password='pi password 1')['token']; ct = api('tokens/add', pre=N, name='c', scope='control', password='pi password 1')['token']
    keep = list(jar); jar.clear()
    ok('token reads reports with a plain GET', b'"chain"' in get(18602, '/api/overview', rd)[1])
    ok('token cannot reach keys, settings or files', all(api(x, port=18602, tok=t, which='fne', name='fne-config.yml', kind='TEK', index=0, password='pi password 1').get('code') == 403 for t in (rd, ct) for x in ('keys', 'settings', 'files/get', 'keys/reveal', 'backup', 'tokens/add', 'install', 'feeds')))
    ok('read token cannot send', api('control/run', port=18602, tok=rd, id='fne-units')['code'] == 403)
    ok('control token runs a harmless command', 'result' in api('control/run', port=18602, tok=ct, id='fne-units'))
    ok('control token cannot inhibit', all(api(a, port=18602, tok=ct, **k)['code'] in (400, 403) for a, k in (('control/run', dict(id='p25-inhibit', values=dict(dstId=1))), ('radios/command', dict(rid=1, command='inhibit')))))
    ok('made-up token refused', api('overview', port=18602, tok='dvm_x')['code'] == 401)
    api('login', password=PW); api('login', pre=N, password='pi password 1')

    # ---- every command DVM has
    fill = dict(rid='48207', tg='100', peer='100001', int='1', text='x', hex24='00' * 12, onoff='0', mode='p25', ints='100001')
    skip, bads = ('kill', 'kill-now'), []
    for c in api('control', pre=N)['commands']:
        if c['id'] in skip:
            continue
        v = {x['name']: x['choices'][0] if x['choices'] else '127.0.0.1' if x['name'] == 'address' else fill[x['type']] for x in c['fields']}
        r = api('control/run', pre=N, id=c['id'], values=v)
        if 'result' not in r and not re.search(r'not enabled|already pending|Host is auth|unhandled|was not valid LLID|CC is|no channel', r['error']):
            bads.append((c['id'], r['error']))
    print('     commands DVM turned down:', bads)
    ok('every command reaches DVM and gets a real answer', not [b for b in bads if re.search(r'not a valid|was not|answering|404|error 4', b[1])], bads)
    ok('all %d commands listed' % len(control.C), len(api('control', pre=N)['commands']) == len(control.C))
    ok('bad values refused', 'not valid' in api('control/run', pre=N, id='p25-check', values=dict(dstId='1; x'))['error'])
    api('channel/save', pre=N, mode='bench', tx=441.0, nac='293', nomodem=True)

    # ---- bridge and patch, sharing keys with the FNE
    ok('not installed yet', 'Install it first' in api('extra/save', pre=N, which='patch')['error'])
    api('install', pre=N, want=['bridge', 'patch']); until(lambda: api('job', pre=N, job='install')['ok'])
    api('keys/add', pre=N, kind='TEK', name='V', kid=0x1A, sln=1)
    r = api('extra/save', pre=N, which='patch', mode='p25', sourceTGID=1, destinationTGID=2, twoWay=True, srcKey='1A'); ok('patch on', r == {}, r)
    r = api('extra/save', pre=N, which='bridge', mode='p25', tg=1, source=9001, audio='udp'); ok('bridge on', r == {}, r)
    ids = lambda: {p['peerId'] for p in api('network', pre=N)['peers'] if p['connected']}
    ok('site, bridge and patch are all logged in', until(lambda: ids() == {100001, 100901, 100902}), ids())
    lg = until(lambda: [x['text'] for x in api('log', pre=N, src='patch')['rows'] if 'Key ID' in x['text']]); ok('patch reads the key ID as hex', lg and '001A' in ' '.join(lg), lg)
    ok('patch talkgroups must differ', 'different' in api('extra/save', pre=N, which='patch', mode='p25', sourceTGID=1, destinationTGID=1)['error'])
    ok('only listed machines', api('peers/only', pre=N, on=True) == {})
    ok('nothing got cut off', until(lambda: ids() == {100001, 100901, 100902}), ids())
    ok('cannot cut off this machine itself', 'its own radio side' in api('peers/delete', pre=N, peerId=100001)['error'])
    r = api('upstream/save', pre=N, name='OTHER', masterAddress='fne.example.net', masterPort=62031, peerId=9000991, password='pw', encrypted=False, enable=False); ok('link to another FNE', r == {}, r)
    up = api('peers', pre=N)['upstream']; ok('it is listed without its password', [u['name'] for u in up] == ['MASTERFNE', 'OTHER'] and 'password' not in up[1], up)
    ok('remove one', api('upstream/save', pre=N, index=0, delete=True) == {} and [u['name'] for u in api('peers', pre=N)['upstream']] == ['OTHER'])
    ok('FNE still runs', until(lambda: ids() == {100001, 100901, 100902}), ids())
    r = api('tg/save', pre=N, tgid=7, name='Seven', alias='', permittedRids='48207, 48208', rewrite='100001:9:1'); tg = [t for t in api('network', pre=N)['tgs'] if t['source']['tgid'] == 7][0]
    ok('talkgroup routing rules', tg['config']['permittedRids'] == [48207, 48208] and tg['config']['rewrite'] == [dict(peerid=100001, tgid=9, slot=1)], tg)

    # ---- calibration
    ok('calibration starts', api('cal/start', pre=N) == {})
    ok('DVM answers', until(lambda: 'Modem Ready' in api('cal/poll', pre=N)['text'] or not api('cal/poll', pre=N)['running']))
    ok('only calibration keys get through', api('cal/send', pre=N, keys='q\nrm').get('code') == 400)
    api('cal/stop', pre=N); ok('dvmhost comes back', until(lambda: 100001 in ids()))

    # ---- rekey over IP
    if len(sys.argv) > 2:
        api('radios/new', pre=N, rid=48207, alias='APX', password='pi password 1')
        r = api('network/kmf', pre=N, enable=True, overIp=True, rsi=9999999, warmStart=True, changeover=True, debug=False); ok('rekey over IP on', r == {}, r)
        rr = [x for x in api('radios', pre=N)['radios'] if x['rid'] == 48207][0]; ok('radio got an address', rr['ip'] == '10.25.25.10', rr)
        s = api('radios/sheet', pre=N, rid=48207, password='pi password 1'); ok('load sheet has the IP settings', s['over_ip'] == dict(kmf='10.25.25.1', port=64414, radio='10.25.25.10'), s)
        api('peers/only', pre=N, on=False); until(lambda: 100001 in ids())
        cf = open(T + '/pi/run/fne-config.yml').read(); m = cf[cf.index('\nmaster:'):]; g = lambda k: re.search(r'\n    %s: "?([^"\s]+)' % k, m).group(1)
        time.sleep(5)      # a busy machine needs a moment to load the keys after the restart
        out = subprocess.run([sys.argv[2], g('port'), g('password'), g('presharedKey'), '48207', '10.25.25.10', '10.25.25.1'], capture_output=True, text=True).stdout
        ok('pretend radio registers over IP', 'message 0x26' in out, out[-400:])
        ok('and the KMF starts its rekey over IP', 'message 0x20' in out, out[-400:])
        rk = api('rekeys', pre=N)['rekeys']; ok('the rekey page shows it', rk and rk[0]['rid'] == 48207 and rk[0]['steps'][0]['id'] == 'request', rk)
        ok('MQTT told the story, without keys', until(lambda: [g_ for g_ in got if g_[0] == 'dvm/PI/rekey']) and s['key'] not in json.dumps([str(g_) for g_ in got]))
    ok('syslog lines arrive', until(lambda: any(b'dvmfne' in x and x.startswith(b'<') for x in logs)), logs[:2])

    ok('leave the suite', api('hub/remove', id=node[0]['id']) == {} and api('overview', pre=N)['code'] == 404)
    print('\n%d checks passed' % n)
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        p.wait()
    for d in os.listdir(T):
        o = os.path.join(T, d, 'out')
        if os.path.exists(o) and 'Traceback' in open(o).read():
            print(d, open(o).read()[-2500:])
    shutil.rmtree(T, True)
