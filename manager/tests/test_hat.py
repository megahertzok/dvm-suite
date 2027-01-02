#!/usr/bin/env python3
"""A pretend hotspot board on the real dvmhost and dvmfne.

  python3 tests/test_hat.py BINDIR AIR

The board hands dvmhost a radio's data registration, the way an APX sends it
before a rekey over IP, then checks that the answer is really put on the air.
DVM as released logs "transmitting" on a simplex board and sends nothing.
"""
import glob, http.cookiejar, json, os, pty, random, subprocess, sys, tempfile, threading, time, tty, urllib.error, urllib.request
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
bindir, AIR, T, PORT, PW = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), tempfile.mkdtemp(), 18447, 'correct horse battery'


class Hat(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.m, self.s = pty.openpty()
        tty.setraw(self.s)
        self.port, self.sent, self.config = os.ttyname(self.s), [], None
        self.rx = self.tx = 0          # where the board really listens and sends
        self.radio = None              # a keyed radio: its frequency as this board sees it
        self.keyed, self.tx_log, self.p25 = False, [], False
        threading.Thread(target=self.air, daemon=True).start()

    def air(self):
        """A radio sending the 1011 Hz pattern. Errors grow with distance from center, then nothing decodes."""
        ldu = bytes.fromhex(open(here + '/tests/ldu1.hex').read())
        while True:
            time.sleep(0.18)
            off = abs(self.rx - self.radio) if self.radio else 9999
            if off > 1050 or not self.p25 or self.keyed:
                continue
            f, rate = bytearray(ldu), 0.002 + 0.10 * max(0, off - 450) / 600
            for bit in range(120, len(f) * 8):
                if random.random() < rate:
                    f[bit // 8] ^= 0x80 >> bit % 8
            self.hear(bytes(f))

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
                elif cmd == 0x02 and not body[0] & 0x80:      # one-antenna firmware refuses duplex
                    self.say(0x7F, bytes([cmd, 2]))
                else:
                    if cmd == 0x02:
                        self.config, self.keyed, self.p25 = body, False, body[3] == 2
                    elif cmd == 0x06:
                        self.rx, self.tx = (int.from_bytes(body[i:i + 4], 'little') for i in (1, 5))
                    elif cmd == 0x08:
                        self.keyed = body[0] == 1
                        self.tx_log.append((self.keyed, self.tx, self.config[3]))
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
    got = [x for x in (air('read', f.hex()) for f in hat.sent if len(set(f)) > 1) if x.startswith('fmt')]
    ok('the request is acknowledged first', got and got[0].startswith('fmt=03') and 'llid=48207 out=1' in got[0], got)
    ok('the board was really given the answer to send', any('sap=20 llid=48207 out=1 type=4' in x for x in got), dict(frames=[len(f) for f in hat.sent], packets=got))
    print('     on the air: ' + '; '.join(got))
    ok('each sent once, and the radio\'s own request is not repeated', len(got) == 2, got)
    ok('the lead-in is the sync pattern', hat.sent[0] == b'\x77' * 25, hat.sent[0].hex())

    # ---- a whole rekey by radio ID, with a radio that wants voice keys wrapped with its UKEK, as an APX does
    api('keys/add', kind='TEK', name='Voice', kid=1001, sln=1001, key='5A' * 32)
    k = [x for x in api('keys')['keys'] if x['kind'] == 'UKEK'][0]
    ukek = api('keys/reveal', kind='UKEK', index=k['index'], password=PW)['key']
    def heard(what, temp=''):
        for f in list(hat.sent):
            if len(f) > 27 and len(set(f)) > 1:
                x = air('open', f.hex(), ukek, *([temp] if temp else []))
                if x.startswith(what):
                    return dict(p.split('=') for p in x.split() if '=' in p)
    time.sleep(3); hat.sent.clear(); hat.hear(bytes.fromhex(air('hello', 48207, 0x293, 1)))
    w = until(lambda: heard('warm clear'), 15); ok('the KMF sends a temporary key the UKEK opens', w and w['kek'] == str(k['kid']) and len(w['key']) == 64, w)
    ok('its message number starts above anything an earlier run could have used, so the radio takes it', w and int(w['mn']) >= 4096, w and w['mn'])
    # a weak signal: the radio's answer arrives damaged, so DVM asks for just those blocks
    info = lambda f: dict(p.split('=') for p in air('blocks', f.hex()).split())
    frames = lambda fmt, sap=None: [f for f in list(hat.sent) if len(f) > 27 and len(set(f)) > 1 and info(f).get('fmt') == fmt and sap in (None, info(f).get('sap'))]
    answer = air('ack', 48207, 0x293, 2, w['key'], w['kid'], 0x20, w['mn'], w['kid'], 0)
    time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('spoil', answer, '0,1')))
    until(lambda: frames('03'), 10); asked = [air('flags', f.hex()) for f in frames('03')]
    ok('a damaged answer: DVM lists the blocks it is missing, the standard way', asked == ['class=2 type=0 n=2 missing=0,1'], asked)
    time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('part', answer, '0,1')))
    # and the voice key reaches the radio with holes in it, more than once
    until(lambda: frames('16', '01'), 15); whole = frames('16', '01'); ok('and those blocks complete the answer', len(whole) == 1 and info(whole[0])['count'] == '7', hat.sent)
    n = info(whole[0])['n']; held = air('spoil', whole[0].hex(), '2,5,6')
    def again(miss):
        time.sleep(1.5); hat.sent.clear(); hat.hear(bytes.fromhex(air('sack', 48207, 0x293, n, 7, miss))); until(lambda: frames('16', '01'), 10); time.sleep(.5)
        return [(info(f)['full'], info(f)['good'], f) for f in frames('16', '01')]
    g = again('2,5,6'); ok('the radio missed 3 blocks: only those are sent again', [x[:2] for x in g] == [('0', '2,5,6')], g)
    held = air('merge', held, air('spoil', g[0][2].hex(), '1')); g = again('5'); ok('still one missing: only that one', [x[:2] for x in g] == [('0', '5')], g)
    held = air('merge', held, g[0][2].hex()); ok('the radio has a whole packet', air('open', held, ukek, w['key']).startswith('rekey encrypted'), air('blocks', held))
    g = again('5'); ok('the same one again', [x[:2] for x in g] == [('0', '5')], g)
    g = again('5'); ok('a radio that does not keep blocks gets the whole packet', [x[:2] for x in g] == [('1', '0,1,2,3,4,5,6')], g)
    time.sleep(1.5); hat.sent.clear(); hat.hear(bytes.fromhex(air('sack', 48207, 0x293, n, 7, '5'))); until(lambda: frames('03'), 10)
    ok('then it gives up, and says so', until(lambda: seen('exceeded retries'), 5) and not frames('16', '01'))
    hat.sent.append(whole[0])
    v = until(lambda: heard('rekey encrypted', w['key']), 15); ok('the voice key is wrapped with the UKEK', v and v['kid'] == '1001' and v['kek'] == str(k['kid']) and v['key'] == '5A' * 32, v or [air('open', f.hex(), ukek, w['key']) for f in hat.sent if len(f) > 27])
    time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, 3, w['key'], w['kid'], 0x1E, v['mn'], 1001, 0)))
    ok('an answer under the temporary key finishes it', until(lambda: seen('CHANGEOVER_CMD'), 15), seen('KMM')[-3:])
    sw = until(lambda: heard('switch encrypted', '5A' * 32), 15)
    ok('the switch message really goes on the air, under the key the radio just took', sw and (sw['outer'], sw['mackid'], sw['mac']) == ('1001', '1001', 'good'), (sw, [x['text'] for x in seen('KMM')[-4:]]))
    time.sleep(2); hat.hear(bytes.fromhex(air('switched', 48207, 0x293, 4, '5A' * 32, 1001, sw['mn'])))
    ok('the radio says it switched, and the rekey is over', until(lambda: seen('CHANGEOVER_RSP'), 15) and until(lambda: any('switched' in s['title'] for r in api('rekeys')['rekeys'] for s in r['steps']), 10), api('rekeys'))
    nl = until(lambda: heard('null', '5A' * 32), 15)
    ok('then the radio is told the update is over: a Null Command, signed and numbered under its voice key', nl and (nl['mackid'], nl['mac'], nl['rk']) == ('1001', 'good', '0') and int(nl['mn']) > int(sw['mn']), (nl, [x['text'] for x in seen('KMM')[-3:]]))
    ok('and the page says so', until(lambda: any('update is over' in s['title'] for r in api('rekeys')['rekeys'] for s in r['steps']), 10), api('rekeys'))
    kept = glob.glob(T + '/**/kmf-message-numbers.dat', recursive=True)
    ok('the message numbers are kept for the next run, beside the key file', kept and '48207 %d' % (int(nl['mn']) + 1) in open(kept[0]).read(), (kept, kept and open(kept[0]).read()))
    for n, name, req in ((7, 'in the clear', air('hello', 48207, 0x293, 7)), (9, 'encrypted with its voice key', air('ehello', 48207, 0x293, 9, '5A' * 32, 1001))):
        time.sleep(3); hat.sent.clear(); hat.hear(bytes.fromhex(req))
        w2 = until(lambda: heard('warm clear'), 15); ok('asks again, ' + name, w2 and len(w2['key']) == 64, [x['text'] for x in seen('KMM')[-4:]])
        time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, n + 1, w2['key'], w2['kid'], 0x20, w2['mn'], w2['kid'], 0)))
        v2 = until(lambda: heard('rekey encrypted', w2['key']), 15); ok('  and gets its key again', v2 and v2['key'] == '5A' * 32, v2)
        time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, n + 2, w2['key'], w2['kid'], 0x1E, v2['mn'], 1001, 0)))
        ok('  and is told to switch', until(lambda: heard('switch encrypted', '5A' * 32), 15))
    shown = lambda: [s for r in api('rekeys')['rekeys'] for s in r['steps'] if '1001 dec (03E9 hex)' in s['title'] and s['state'] == 'ok']
    ok('the page shows the key accepted, in decimal and hex', until(shown, 10), api('rekeys'))

    # ---- radio commands on a conventional channel, and a rekey the KMF starts
    tsdus = lambda: [x for x in (air('tsdu', f.hex()) for f in list(hat.sent) if len(f) == 45) if x.startswith('lco')]
    time.sleep(2); hat.sent.clear(); r = api('radios/command', command='check', rid=48207); ok('a radio check is accepted', 'error' not in r, r)
    ok('and really goes on the air', until(lambda: [x for x in tsdus() if 'lco=24' in x and 'dst=48207' in x and 'func=0' in x], 10), tsdus())
    time.sleep(1); hat.hear(bytes.fromhex(air('tsack', 48207, 0x293, 128)))
    ok('the radio\'s answer reaches the FNE', until(lambda: any(o.get('operation') == 'radio-check' and o.get('state') == 'succeeded' for o in api('commands')['fne']), 10), [(o.get('operation'), o.get('state')) for o in api('commands')['fne']])
    ok('and the Radios page knows', until(lambda: any(c['dir'] == 'answer' and c['radio'] == 48207 for c in api('commands')['sent']), 5), list(api('commands')['sent']))
    hat.sent.clear(); api('radios/command', command='page', rid=48207)
    ok('a call alert goes on the air', until(lambda: [x for x in tsdus() if 'lco=1f' in x and 'dst=48207' in x], 10), tsdus())
    hat.sent.clear(); api('radios/command', command='inhibit', rid=48207)
    ok('an inhibit goes on the air', until(lambda: [x for x in tsdus() if 'lco=24' in x and 'func=127' in x], 10), tsdus())
    hat.sent.clear(); r = api('radios/command', command='monitor', rid=48207, txMult=2); ok('a radio monitor is accepted', r.get('state') == 'pending', r)
    ok('and goes on the air, for 20 seconds', until(lambda: [x for x in tsdus() if 'lco=1d' in x and 'monitor=48207' in x and 'txmult=2' in x], 10), tsdus())
    # the orange button: on a simplex board, DVM as released logs the acknowledgment and never sends it
    time.sleep(1); hat.sent.clear(); hat.hear(bytes.fromhex(air('emerg', 48207, 0x293, 1)))
    ok('an emergency alarm is acknowledged on the air, to the radio', until(lambda: [x for x in tsdus() if 'lco=20' in x and 'svc=27' in x and 'to=48207' in x], 10), tsdus())
    ok('and the Radios page heard it', until(lambda: any(x['rid'] == 48207 and x.get('what') == 'emergency' for x in api('radios')['radios']), 5), api('radios')['radios'])
    time.sleep(1); hat.sent.clear(); r = api('radios/command', command='rekey', rid=48207); ok('the KMF can start a rekey itself', 'error' not in r, r)
    w3 = until(lambda: heard('warm clear'), 15); ok('a warm start goes out with no request from the radio', w3 and len(w3['key']) == 64, [x['text'] for x in seen('KMM')[-3:]])
    ok('a second one is refused while the first waits', 'already' in api('radios/command', command='rekey', rid=48207).get('error', ''))
    time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, 5, w3['key'], w3['kid'], 0x20, w3['mn'], w3['kid'], 0)))
    v3 = until(lambda: heard('rekey encrypted', w3['key']), 15); ok('and the radio gets its key again', v3 and v3['key'] == '5A' * 32, v3)
    time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, 6, w3['key'], w3['kid'], 0x1E, v3['mn'], 1001, 0)))
    kmfrun = lambda: [r for r in api('rekeys')['rekeys'] if any('KMF asked' in s['title'] for s in r['steps'])]
    ok('the tracker calls it a KMF-started rekey', until(kmfrun, 10))
    ok('and sees the key accepted', until(lambda: any(s['id'] == 'key' and s['state'] == 'ok' for s in kmfrun()[0]['steps']), 15), kmfrun())
    # rekey when heard: queue it, then let the radio finish a voice call
    api('radios/bulk', rids=[48207], action='queue'); ok('a rekey can wait for the radio', api('radios')['radios'][0].get('pending'))
    time.sleep(3); hat.sent.clear(); hat.hear(bytes.fromhex(air('tsack', 48207, 0x293, 128)))
    ok('a radio heard again gets the warm start by itself', until(lambda: heard('warm clear'), 15), (api('commands'), [x['text'] for x in seen('KMM')[-3:]], open(T + '/out').read()[-1500:]))
    api('radios/bulk', rids=[48207], action='unqueue'); ok('and it can be called off', not api('radios')['radios'][0].get('pending'))

    # ---- a radio that answers nothing: the site sends the packet again, the KMF sends the message again, then the page queues it
    ups = len(seen('Host is up and running'))
    r = api('network/kmf', enable=True, overIp=False, rsi=9999999, warmStart=True, changeover=True, debug=False, responseTimeout=10, attempts=2, leadInMs=400, resendWait=3, resendAttempts=1, resendWhole=True, retryMinutes=1, retryMax=3)
    ok('the retry settings save', r == {}, r); until(lambda: len(seen('Host is up and running')) > ups, 90); until(link, 60); time.sleep(3)
    k2 = api('network')['kmf']; ok('and read back, KMF and site', (k2['responseTimeout'], k2['attempts'], k2['leadInMs'], k2['resendWait'], k2['resendWhole'], k2['retryMinutes']) == (10, 2, 400, 3, True, 1), k2)
    hat.sent.clear(); api('radios/command', command='rekey', rid=48207)
    w4 = until(lambda: heard('warm clear'), 15); ok('a warm start goes out', w4 and w4['mn'], w4)
    ok('the lead-in is as long as asked: 400 ms is 20 frames of sync', until(lambda: len([f for f in hat.sent if f == b'\x77' * 25]) >= 20, 5), len([f for f in hat.sent if f == b'\x77' * 25]))
    ok('the radio says nothing, so the site sends the whole packet again by itself', until(lambda: seen('no answer from 48207 in 3 s, resending all 5 blocks, attempt = 1'), 10), [x['text'] for x in seen('no answer')])
    warms = lambda: [x for x in (air('open', f.hex(), ukek) for f in list(hat.sent) if len(f) > 27 and len(set(f)) > 1) if x.startswith('warm')]
    ok('and it is the same warm start, twice on the air', until(lambda: len(warms()) >= 2, 5) and warms()[0] == warms()[1], warms())
    ok('then gives up on that packet, after the one resend allowed', until(lambda: seen('no answer from 48207 after 2 sends, giving up'), 10))
    ok('the KMF sends the warm start again, with a new number and the same temporary key', until(lambda: seen('Warm-Start acknowledgment timed out; sending it again, RSI = 48207, attempt = 2/2'), 12) and until(lambda: len({w.split('mn=')[1].split()[0] for w in warms()}) >= 2, 10) and len({w.split('kid=')[1].split()[0] for w in warms()}) == 1, warms())
    ok('the ladder says so', until(lambda: any('sent again (2/2)' in s['title'].lower() for r in api('rekeys')['rekeys'] for s in r['steps']), 5), api('rekeys')['rekeys'][-1]['steps'])
    hat.sent.clear(); w5 = until(lambda: heard('warm clear'), 15)
    time.sleep(1); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, 7, w5['key'], w5['kid'], 0x20, w5['mn'], w5['kid'], 0)))
    v5 = until(lambda: heard('rekey encrypted', w5['key']), 15); ok('an answer to the second warm start is taken, and the keys follow', v5 and v5['key'] == '5A' * 32, [x['text'] for x in seen('KMM')[-4:]])
    ok('no answer to the keys: the KMF sends the Rekey Command again', until(lambda: seen('Rekey acknowledgment timed out; sending the Rekey Command again, RSI = 48207, attempt = 2/2'), 15))
    v6 = until(lambda: [x for x in [heard('rekey encrypted', w5['key'])] if x and x['mn'] != v5['mn']], 10)
    time.sleep(1); hat.hear(bytes.fromhex(air('ack', 48207, 0x293, 8, w5['key'], w5['kid'], 0x1E, v5['mn'], 1001, 0)))
    ok('an answer to the first send of the keys still counts', until(lambda: seen('CHANGEOVER_CMD') and api('rekeys')['rekeys'][-1]['steps'] and any(s['id'] == 'key' and s['state'] == 'ok' for s in api('rekeys')['rekeys'][-1]['steps']), 15), api('rekeys')['rekeys'][-1]['steps'])
    # and a rekey that never gets anywhere goes on the queue and is tried again on the timer
    hat.sent.clear(); api('radios/command', command='rekey', rid=48207)
    ok('a rekey nobody answers is queued by itself', until(lambda: api('radios')['radios'][0].get('pending'), 60), api('radios')['radios'][0])
    ok('and tried again on the timer, with the count on the page', until(lambda: (api('radios')['radios'][0].get('pending') or {}).get('tries', 0) >= 1, 150), api('radios')['radios'][0].get('pending'))
    api('radios/bulk', rids=[48207], action='unqueue')
    ups = len(seen('Host is up and running'))
    r = api('network/kmf', enable=True, overIp=False, rsi=9999999, warmStart=True, changeover=True, debug=False, responseTimeout=30, attempts=3, leadInMs=250, resendWait=12, resendAttempts=4, resendWhole=False, retryMinutes=10, retryMax=48)
    until(lambda: len(seen('Host is up and running')) > ups, 90); until(link, 60); time.sleep(3)

    # ---- the rest of a rekey over IP, through the same board
    packets = lambda: [x for x in (air('read', f.hex()) for f in list(hat.sent) if len(f) > 27 and len(set(f)) > 1) if x.startswith('fmt')]
    if os.path.exists('/dev/net/tun') and os.geteuid() == 0:
        r = api('network/kmf', enable=True, overIp=True, rsi=9999999, warmStart=True, changeover=True, debug=False); ok('rekey over IP on', r == {}, r)
        time.sleep(8); until(link, 60); time.sleep(3); hat.sent.clear()
        ip = [x for x in api('radios')['radios'] if x['rid'] == 48207][0]['ip']
        hat.hear(bytes.fromhex(air('connect', 48207, 0x293, 0))); until(lambda: len(packets()) >= 2); got = packets()
        ok('registers, and gets the address on its page', any('type=4 ip=' + ip in x for x in got), (ip, got))
        time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('kmm', 48207, 0x293, 1, ip, 'register')))
        ok('the KMF answers its registration', until(lambda: any('kmm=26' in x for x in packets()), 15), packets())
        time.sleep(2); hat.sent.clear(); hat.hear(bytes.fromhex(air('kmm', 48207, 0x293, 2, ip, 'rekey')))
        ok('the KMF starts the rekey, on the air', until(lambda: any('kmm=20' in x for x in packets()), 15), packets())

    # ---- calibration -------------------------------------------------------
    F, ERR = 450150000, 415            # this board hears 450.150 MHz at 450.150415
    ok('a frequency the board cannot do is refused', 'outside' in api('cal/start', freq=770.0).get('error', ''))
    ok('calibrate at a frequency I pick', api('cal/start', freq=450.025) == {} and until(lambda: api('cal/poll').get('ready')), api('cal/poll'))
    ok('the board went there', until(lambda: hat.rx == 450025000), hat.rx)
    api('cal/sweep'); time.sleep(3)
    ok('it waits for a radio', api('cal/poll')['auto']['state'] == 'listening', api('cal/poll')['auto'])
    hat.radio = 450025000 + ERR
    t = time.time(); drop = [False]

    def state():
        a = api('cal/poll')['auto']
        if a['state'] == 'measuring' and len(a['points']) > 6 and not drop[0]:
            drop[0] = True; hat.radio = None       # lets go of the button partway
        if a['state'] == 'again' and not hat.radio:
            hat.radio = 450025000 + ERR
        return a if a['state'] in ('done', 'failed', 'stopped') else None
    a = until(state, 150)
    ok('found the offset by itself, even when the radio let go partway', drop[0] and a and a['state'] == 'done' and abs(a['best'] - ERR) <= 60 and a['ber'] < 1, a)
    print('     %+d Hz found, %+d Hz real, %.2f%% errors, %d s' % (a['best'], ERR, a['ber'], time.time() - t))
    hat.radio = None
    api('cal/tx', on=True, offset=300)
    ok('transmits the test pattern at the offset', until(lambda: hat.keyed and hat.tx == 450025300), hat.tx_log)
    api('cal/tx', on=True, offset=400)
    ok('a new offset keeps it transmitting', until(lambda: hat.keyed and hat.tx == 450025400) and api('cal/poll')['tx'], hat.tx_log)
    api('cal/tx', on=False)
    ok('and stops', until(lambda: not hat.keyed) and not api('cal/poll')['tx'])
    k = api('cal/keep', rx=a['best'], tx=a['best'])
    api('cal/stop')
    c = api('channel')
    ok('saved to the channel, which has not moved', c['rxTuning'] == k['saved']['rxTuning'] and c['tx'] == 450.15 and abs(c['txTuning'] - ERR) <= 60, c)
    ok('dvmhost is back with the new tuning', until(lambda: hat.rx == F + c['rxTuning'] and link(), 60), hat.rx)
    print('hat ok')
finally:
    p.terminate(); p.wait(20)
