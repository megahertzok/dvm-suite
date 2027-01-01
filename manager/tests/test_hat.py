#!/usr/bin/env python3
"""A pretend hotspot board on the real dvmhost and dvmfne.

  python3 tests/test_hat.py BINDIR AIR

The board hands dvmhost a radio's data registration, the way an APX sends it
before a rekey over IP, then checks that the answer is really put on the air.
DVM as released logs "transmitting" on a simplex board and sends nothing.
"""
import http.cookiejar, json, os, pty, select, subprocess, sys, tempfile, threading, time, tty, urllib.error, urllib.request
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
bindir, AIR, T, PORT, PW = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), tempfile.mkdtemp(), 18447, 'correct horse battery'


class Hat(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.m, self.s = pty.openpty()
        tty.setraw(self.s)
        self.port, self.sent, self.config = os.ttyname(self.s), [], None

    def say(self, cmd, body=b''):
        os.write(self.m, bytes([0xFE, 3 + len(body), cmd]) + body)

    def run(self):
        buf = b''
        while True:
            buf += os.read(self.m, 2048)
            while len(buf) >= 4 or (len(buf) == 3 and buf[1] == 3):
                if buf[0] == 0xFE:
                    n, at = buf[1], 2
                elif buf[0] == 0xFD:
                    n, at = buf[1] << 8 | buf[2], 3
                else:
                    buf = buf[1:]
                    continue
                if len(buf) < n:
                    break
                f, buf = buf[:n], buf[n:]
                cmd, body = f[at], f[at + 1:]
                if cmd == 0x00:
                    self.say(0, bytes([4, 2]) + bytes(16) + b'Pretend simplex hotspot board')
                elif cmd == 0x01:   # hotspot + P25, mode P25, not sending, room for 8 frames
                    self.say(1, bytes([0x09, 2, 0, 0, 0, 0, 0, 8, 0, 0, 0, 0]))
                elif cmd == 0xE0:
                    self.say(0x7F, bytes([cmd, 1]))
                elif cmd == 0x31:
                    self.sent.append(body[1:])
                else:
                    if cmd == 0x02:
                        self.config = body
                    self.say(0x70, bytes([cmd]))

    def hear(self, frame):
        self.say(0x31, b'\x01' + frame)


def air(*a):
    return subprocess.run([AIR, *map(str, a)], capture_output=True, text=True).stdout.strip()


op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def api(path, **d):
    q = urllib.request.Request('http://127.0.0.1:%d/api/%s' % (PORT, path), data=json.dumps(d).encode(), headers={'X-DVM': '1'})
    try:
        return json.loads(op.open(q).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def until(fn, secs=30):
    end = time.time() + secs
    while time.time() < end:
        try:
            r = fn()
            if r:
                return r
        except OSError:
            pass
        time.sleep(0.3)


def ok(name, cond, info=''):
    print('%s %s' % ('ok  ' if cond else 'FAIL', name), '' if cond else info, flush=True)
    if not cond:
        raise SystemExit(1)


hat = Hat(); hat.start()
subprocess.run(['gcc', '-shared', '-fPIC', '-o', T + '/noline.so', here + '/tests/noline.c', '-ldl'], check=True)
p = subprocess.Popen([sys.executable, here + '/dvm_manager.py', '--conf', T + '/etc', '--logs', T + '/log', '--run', T + '/run', '--bin', bindir, '--http',
                      '--listen', '127.0.0.1', '--port', str(PORT), '--services', 'process'], stdout=open(T + '/out', 'w'), stderr=subprocess.STDOUT,
                     env=dict(os.environ, LD_PRELOAD=T + '/noline.so'))
try:
    code = until(lambda: open(T + '/etc/setup-code').read())
    until(lambda: 'error' not in api('claim', code=code, password=PW) or None)
    r = api('setup', role='both', license=True, name='HAT', channel=dict(tx=450.15, nac='293', mode='bench', port=hat.port))
    ok('setup with a simplex board', r == {}, r)
    api('radios/new', rid=48207, alias='Test APX', password=PW)
    link = lambda: {c['id']: c for c in api('overview')['chain']}.get('link', {}).get('state') == 'ok'
    ok('dvmhost started on the board and logged in', until(link, 60) and hat.config)
    time.sleep(6)
    seen = lambda w: [x for s in ('fne', 'host') for x in api('log', src=s)['rows'] if w in x['text']]
    hat.sent.clear()
    hat.hear(bytes.fromhex(air('connect', 48207, 0x293, 0)))
    ok('the FNE accepted the registration', until(lambda: seen('registration ACCEPT')))
    ok('dvmhost says it is transmitting', until(lambda: seen('transmitting network PDU')))
    time.sleep(3)
    got = [x for x in (air('read', f.hex()) for f in hat.sent if len(f) >= 60 and any(f)) if x.startswith('fmt')]
    ok('the board was really given the answer to send', any('sap=20 llid=48207 out=1 type=4' in x for x in got), dict(frames=[len(f) for f in hat.sent], packets=got))
    print('     on the air: ' + '; '.join(got))
    ok('sent once, and the radio\'s own request is not repeated', len(got) == 1, got)
finally:
    p.terminate(); p.wait(20)
