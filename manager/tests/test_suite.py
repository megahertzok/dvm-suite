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


class WS:
    """The least WebSocket client that works: masked frames out, plain frames in."""
    def __init__(self, sock):
        self.s = sock

    def send(self, data):
        op = 1 if isinstance(data, str) else 2
        data = data.encode() if isinstance(data, str) else data
        n, mask = len(data), os.urandom(4)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else b'\xfe' + n.to_bytes(2, 'big'))
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        h = self._r(2); op, n = h[0] & 15, h[1] & 127
        if n == 126:
            n = int.from_bytes(self._r(2), 'big')
        return op, self._r(n)

    def _r(self, n):
        b = b''
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise ConnectionError
            b += c
        return b

    def close(self):
        self.s.close()


def wsock(port, path, cookie=None, origin=None):
    """Open a WebSocket with the signed-in cookie, or return None when the server says no."""
    if cookie is None:
        cookie = '; '.join('%s=%s' % (c.name, c.value) for c in jar if c.name == 'dvm')
    raw = socket.create_connection(('127.0.0.1', port), timeout=30)
    s = CTX.wrap_socket(raw, server_hostname='127.0.0.1')
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(('GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nOrigin: %s\r\nCookie: %s\r\n\r\n'
               % (path, port, key, origin or 'https://127.0.0.1:%d' % port, cookie)).encode())
    head = b''
    while b'\r\n\r\n' not in head:
        c = s.recv(1)
        if not c:
            break
        head += c
    if not head.startswith(b'HTTP/1.1 101'):
        s.close(); return None
    return WS(s)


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

    # ---- bridges and patches: as many as you like, sharing keys with the FNE
    ok('not installed yet', 'Install' in api('audio/save', pre=N, kind='patch', mode='p25', sourceTGID=1, destinationTGID=2)['error'])
    api('install', pre=N, want=['bridge', 'patch']); until(lambda: api('job', pre=N, job='install')['ok'])
    api('keys/add', pre=N, kind='TEK', name='V', kid=0x1A, sln=1)
    ok('a key the FNE does not have is refused', 'not in the key file' in api('audio/save', pre=N, kind='patch', mode='p25', sourceTGID=1, destinationTGID=2, srcKey='2B')['error'])
    r = api('audio/save', pre=N, kind='patch', mode='p25', sourceTGID=1, destinationTGID=2, twoWay=True, srcKey='1A'); ok('patch on', 'id' in r, r); p1 = r['id']
    r = api('audio/save', pre=N, kind='patch', mode='p25', sourceTGID=3, destinationTGID=4, name='Second'); ok('a second patch', 'id' in r, r); p2 = r['id']
    r = api('audio/save', pre=N, kind='bridge', mode='p25', tg=1, source=9001, audio='udp', recvPort=32001); ok('bridge on', 'id' in r, r)
    ok('two bridges cannot listen on one port', 'already receives' in api('audio/save', pre=N, kind='bridge', mode='p25', tg=2, source=9002, audio='udp', recvPort=32001)['error'])
    r = api('audio/save', pre=N, kind='bridge', mode='p25', tg=2, source=9002, audio='udp', recvPort=32003, sendPort=34003); ok('a second bridge', 'id' in r, r); b2 = r['id']
    A = api('audio', pre=N)['instances']
    ok('four of them, each with its own peer ID', len(A) == 4 and len({i['peer'] for i in A}) == 4 and A[0]['name'] == 'Patch 1 to 2' and A[1]['name'] == 'Second' and A[2]['name'] == 'Bridge on talkgroup 1', A)
    ids = lambda: {p['peerId'] for p in api('network', pre=N)['peers'] if p['connected']}
    want = {100001} | {i['peer'] for i in A}
    ok('site, bridges and patches are all logged in', until(lambda: ids() == want), ids())
    lg = until(lambda: [x['text'] for x in api('log', pre=N, src='patch')['rows'] if 'Key ID' in x['text']]); ok('patch reads the key ID as hex', lg and '001A' in ' '.join(lg), lg)
    ok('patch talkgroups must differ', 'different' in api('audio/save', pre=N, kind='patch', mode='p25', sourceTGID=1, destinationTGID=1)['error'])
    ok('stop one', api('audio/service', pre=N, id=p2, action='stop') == {} and until(lambda: ids() == want - {A[1]['peer']}), ids())
    ok('start it again', api('audio/service', pre=N, id=p2, action='start') == {} and until(lambda: ids() == want), ids())
    ok('remove one', api('audio/delete', pre=N, id=b2) == {} and until(lambda: ids() == want - {A[3]['peer']}), ids())
    want -= {A[3]['peer']}
    ok('the overview counts them', api('overview', pre=N)['services']['patch']['state'] == '2 of 2 running', api('overview', pre=N)['services'])
    ok('only listed machines', api('peers/only', pre=N, on=True) == {})
    ok('nothing got cut off', until(lambda: ids() == want), ids())
    ok('cannot cut off this machine itself', 'its own radio side' in api('peers/delete', pre=N, peerId=100001)['error'])

    # ---- the dispatch console: a bridge per channel, audio over a WebSocket
    ok('console needs a radio ID first', 'radio ID first' in api('console/channel', pre=N, tg=1)['error'])
    ok('console settings', api('console/save', pre=N, srcId=9100, name='Desk') == {})
    api('tg/save', pre=N, tgid=1, name='Ops', alias=''); api('tg/save', pre=N, tgid=2, name='Tac', alias=''); api('tg/save', pre=N, tgid=5, name='Locked', alias='', strapping=1)
    ok('a channel must be one of the FNE\'s talkgroups', 'not on this FNE' in api('console/channel', pre=N, tg=77)['error'])
    ok('an encrypted-only talkgroup needs its key', 'encrypted only' in api('console/channel', pre=N, tg=5)['error'])
    ok('a key it does not know is refused', 'not under Keys' in api('console/channel', pre=N, tg=5, key='2B')['error'])
    r = api('console/channel', pre=N, tg=1); ok('console channel, named after the talkgroup', 'id' in r and api('console', pre=N)['channels'][0]['name'] == 'Ops', r)
    ok('one channel per talkgroup', 'already a channel' in api('console/channel', pre=N, tg=1)['error'])
    r2 = api('console/channel', pre=N, tg=2, name='Tac desk'); ok('a second channel, on the talkgroup the patch ties to the first', 'id' in r2, r2)
    v = api('console', pre=N); ok('console lists them, with the talkgroups and keys to pick from', v['srcId'] == 9100 and [c['tg'] for c in v['channels']] == [1, 2] and all(c['running'] for c in v['channels']) and [t['tgid'] for t in v['talkgroups']][:2] == [1, 2] and v['keys'][0]['kid'] == 0x1A, v)
    ok('their bridges logged in', until(lambda: len(ids()) == len(want) + 2), ids())
    ok('it is not among the bridges on the Audio page', all(i['kind'] != 'console' for i in api('audio', pre=N)['instances']))
    pg = api('console/page', pre=N, name='Station 3', a=853.3, b=1006.9, aSec=1, bSec=3, channels=[r['id']]); ok('a page with two tones', 'id' in pg and api('console', pre=N)['pages'][0]['a'] == 853.3, pg)
    ok('a page needs a name', 'name' in api('console/page', pre=N, a=1000)['error'])
    keep = list(jar); api('login', port=18602, password='pi password 1')      # the socket is opened at the machine itself
    ws = wsock(18602, '/ws/console')
    first = json.loads(ws.recv()[1]); ok('the browser gets its number and the channel list', first['ev'] == 'hello' and first['me'] >= 1 and first['channels'][0]['name'] == 'Ops', first)
    ok('a stranger gets no socket', wsock(18602, '/ws/console', cookie='dvm=nope') is None)
    ok('another page cannot open it', wsock(18602, '/ws/console', origin='https://evil.example') is None)
    jar.clear(); [jar.set_cookie(c) for c in keep]
    ws.send(json.dumps(dict(ptt=[0], on=True, what='voice', name='Desk')))
    tone = bytes(2) + b''.join(int(6000 * __import__('math').sin(i / 4)).to_bytes(2, 'little', signed=True) for i in range(160))
    for i in range(60):
        ws.send(b'\x02\x00' + tone[2:]); time.sleep(0.02)
    ws.send(json.dumps(dict(ptt=[0], on=False)))
    calls = until(lambda: [c for c in api('overview', pre=N)['calls'] if c['src'] == 9100 and c['dst'] == 1]); ok('the console talked on talkgroup 1 as radio 9100', calls, api('overview', pre=N)['calls'])
    heard, told, end = [], [], time.time() + 25
    while time.time() < end and not (heard and told):
        kind, data = ws.recv()
        if kind == 2 and data[0] == 1 and data[1] == 1:
            heard.append(int.from_bytes(data[2:6], 'big'))
        elif kind == 1:
            d = json.loads(data)
            if d.get('ev') == 'call' and d.get('n') == 1:
                told.append(d)
    ok('the patch carried it to the other channel: audio frames for the browser', heard and len(data) == 6 + 320, (len(heard), set(heard)))
    ok('and the page was told who is talking there', told and told[0]['on'] and told[0]['src'] == heard[0], told)
    ws.close()
    h = until(lambda: api('console', pre=N)['history']); ok('the console keeps a history of calls', h and h[0]['tg'] in (1, 2) and 'seconds' in h[-1], h)
    p3 = api('console/patch', pre=N, a=r['id'], b=r2['id']); ok('a console patch is refused while a patch already ties them', 'already in a patch' in p3.get('error', ''), p3)

    # ---- the orange button. dvmhost answers the radio on the air by itself; the console shows it until a dispatcher
    # acknowledges it and it is cleared, here or by the radio. The lines are what dvmhost logs, written to its log.
    hostlog = until(lambda: sorted(__import__('glob').glob(T + '/pi/log/HOST-*.log')))[-1]
    said = lambda text: open(hostlog, 'a').write('I: %s.000 (RF) P25, TSDU (Trunking System Data Unit), TSBKO, %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), text))
    said('ISP_EMERG_ALRM_REQ (Emergency Alarm Request), specialInfo1 = $00, specialInfo2 = $00, srcId = 48207, dstId = 2')
    al = until(lambda: [c for c in api('console', pre=N)['channels'] if c['alarm']]); ok('an emergency alarm heard on the air lights its channel', al and al[0]['tg'] == 2 and al[0]['alarm']['src'] == 48207 and al[0]['alarm']['kind'] == 'alarm', al)
    h = api('console', pre=N)['history']; ok('and goes into the history', h and h[-1].get('emergency') is True and h[-1]['src'] == 48207, h[-2:])
    open(hostlog, 'a').write('I: %s.000 (NET) P25, TSDU (Trunking System Data Unit), TSBKO, ISP_EMERG_ALRM_REQ (Emergency Alarm Request), srcId = 48207, dstId = 2\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
    time.sleep(1.5); ok('the FNE echoing it back over the network does not ring twice', len([x for x in api('console', pre=N)['history'] if x.get('emergency') is True]) == 1)
    ack = api('console/ack', pre=N, id=al[0]['id']); ok('a dispatcher acknowledges it, by name', ack.get('alarm', {}).get('ack') == 'dispatcher' and api('console', pre=N)['channels'][1]['alarm']['ack'] == 'dispatcher', ack)
    ok('the history says who', any(x.get('emergency') == 'ack' and x.get('by') == 'dispatcher' for x in api('console', pre=N)['history']))
    said('ISP_CAN_SRV_REQ (Cancel Service Request), AIV = 1, serviceType = $27, reason = $00, srcId = 48207, dstId = 8388610')
    ok('the radio clearing its emergency clears the console', until(lambda: not any(c['alarm'] for c in api('console', pre=N)['channels'])) and any(x.get('emergency') == 'clear' and x.get('by') == 'the radio' for x in api('console', pre=N)['history']), api('console', pre=N)['history'][-3:])
    ok('acknowledging an alarm that is gone is refused', 'no emergency' in api('console/ack', pre=N, id=al[0]['id'])['error'])
    mon = api('console/monitor', pre=N, rid=48207, seconds=20); ok('radio monitor reaches the FNE and waits on the radio', mon.get('state') == 'pending', mon)
    ok('a monitor that is already waiting is refused', 'already pending' in api('console/monitor', pre=N, rid=48207, seconds=10).get('error', ''))
    ok('the Radios page lists it as sent', any(c['what'] == 'monitor' and c['dir'] == 'sent' for c in api('commands', pre=N)['sent']), api('commands', pre=N)['sent'])
    ok('remove the channels', api('console/channel/delete', pre=N, id=r['id']) == {} and api('console/channel/delete', pre=N, id=r2['id']) == {} and api('console', pre=N)['channels'] == [])
    ok('remove the page', api('console/page/delete', pre=N, id=pg['id']) == {} and api('console', pre=N)['pages'] == [])

    r = api('upstream/save', pre=N, name='OTHER', masterAddress='fne.example.net', masterPort=62031, peerId=9000991, password='pw', encrypted=False, enable=False); ok('link to another FNE', r == {}, r)
    up = api('peers', pre=N)['upstream']; ok('it is listed without its password', [u['name'] for u in up] == ['MASTERFNE', 'OTHER'] and 'password' not in up[1], up)
    ok('remove one', api('upstream/save', pre=N, index=0, delete=True) == {} and [u['name'] for u in api('peers', pre=N)['upstream']] == ['OTHER'])
    ok('FNE still runs', until(lambda: ids() == want), ids())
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
    if not os.environ.get('KEEP'):
        shutil.rmtree(T, True)
    else:
        print('kept', T)
