"""Sends what happens here to other systems: MQTT (publish only) and syslog.

Nothing is ever taken in from MQTT, and no key, password or config goes out.
"""
import json, queue, re, socket, ssl, struct, threading, time

SEV = dict(D=7, I=6, W=4, E=3, F=2)


def _s(x):
    b = x.encode()
    return struct.pack('!H', len(b)) + b


def _pkt(kind, body):
    n, ln = len(body), b''
    while True:
        n, b = divmod(n, 128)
        ln += bytes([b | (128 if n else 0)])
        if not n:
            return bytes([kind]) + ln + body


class Mqtt:
    """Just enough MQTT 3.1.1 to publish."""

    def __init__(self, c, will):
        s = socket.create_connection((c['host'], int(c['port'])), 8)
        if c.get('tls'):
            s = ssl.create_default_context().wrap_socket(s, server_hostname=c['host'])
        self.s, self.at = s, time.time()
        flags = 0x02 | 0x04 | 0x20 | (0x80 if c.get('user') else 0) | (0x40 if c.get('password') else 0)
        b = _s('MQTT') + bytes([4, flags]) + struct.pack('!H', 60) + _s('dvm-manager-' + c['id']) + _s(will) + _s('offline')
        b += (_s(c['user']) if c.get('user') else b'') + (_s(c['password']) if c.get('password') else b'')
        s.sendall(_pkt(0x10, b))
        r = s.recv(4)
        if len(r) < 4 or r[3]:
            raise OSError({4: 'wrong user name or password', 5: 'not allowed'}.get(r[3] if len(r) > 3 else 0, 'the broker refused'))

    def pub(self, topic, text, retain=False):
        self.s.sendall(_pkt(0x31 if retain else 0x30, _s(topic) + text.encode()))
        self.at = time.time()

    def keep(self):
        if time.time() - self.at > 30:
            self.s.sendall(b'\xc0\x00'); self.at = time.time()
            self.s.settimeout(8)
            if not self.s.recv(64):
                raise OSError('the broker hung up')


class Feeds(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app, self.q = app, queue.Queue(2000)
        self.state = dict(mqtt='off', syslog='off')
        self.mq, self.sock, self.retry, self.gen = None, None, 0, 0
        app.events.subs.append(self.take)

    def take(self, kind, d):
        try:
            self.q.put_nowait((kind, d))
        except queue.Full:
            pass

    def reset(self):
        self.gen += 1

    def run(self):
        gen, last, chain_at = 0, None, 0
        while True:
            try:
                item = self.q.get(timeout=1)
            except queue.Empty:
                item = None
            c = self.app.settings.get('feeds') or {}
            if gen != self.gen:
                gen, last, self.retry = self.gen, None, 0
                for x in (self.mq and self.mq.s, self.sock):
                    if x:
                        x.close()
                self.mq = self.sock = None
            m = c.get('mqtt') or {}
            if not m.get('enable'):
                self.state['mqtt'] = 'off'
            else:
                self.mqtt(m, item)
                if self.mq and time.time() - chain_at > 10:
                    chain_at = time.time()
                    try:
                        now = [{k: x[k] for k in ('id', 'title', 'state', 'detail')} for x in self.app.overview()['chain']]
                        key = [(x['id'], x['state']) for x in now]
                        if key != last:
                            last = key
                            self.mqtt(m, ('health', now), True)
                    except Exception as e:
                        print('feeds:', e, flush=True)
            if item and item[0] == 'line' and (c.get('syslog') or {}).get('enable'):
                self.syslog(c['syslog'], item[1])
            elif not (c.get('syslog') or {}).get('enable'):
                self.state['syslog'] = 'off'

    def mqtt(self, m, item, retain=False):
        base = '%s/%s' % (m.get('prefix') or 'dvm', re.sub(r'[^A-Za-z0-9_-]', '-', self.app.settings.get('name') or 'site'))
        try:
            if not self.mq:
                if time.time() < self.retry:
                    return
                self.mq = Mqtt(dict(m, id=base.replace('/', '-')), base + '/online')
                self.mq.pub(base + '/online', 'online', True)
                self.state['mqtt'] = 'connected'
            if item and item[0] != 'line':
                self.mq.pub('%s/%s' % (base, item[0]), json.dumps(item[1]), retain)
            self.mq.keep()
        except OSError as e:
            self.mq, self.retry = None, time.time() + 15
            self.state['mqtt'] = 'Not connected: %s' % e

    def syslog(self, c, r):
        if r['lvl'] == 'D' and not c.get('debug'):
            return
        t = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(r['at']))
        msg = '<%d>1 %s %s %s - - - %s' % (16 * 8 + SEV.get(r['lvl'], 6), t, socket.gethostname(), {'fne': 'dvmfne', 'host': 'dvmhost'}.get(r['src'], 'dvm' + r['src']), ((r['tag'] + ' ') if r['tag'] else '') + r['text'])
        b = msg.encode()[:8000]
        try:
            if not self.sock:
                if c.get('tcp'):
                    self.sock = socket.create_connection((c['host'], int(c['port'])), 5)
                else:
                    fam, _, _, _, addr = socket.getaddrinfo(c['host'], int(c['port']), type=socket.SOCK_DGRAM)[0]
                    self.sock = socket.socket(fam, socket.SOCK_DGRAM); self.sock.connect(addr)
            self.sock.sendall(b'%d ' % len(b) + b if c.get('tcp') else b)
            self.state['syslog'] = 'sending'
        except OSError as e:
            self.sock = None
            self.state['syslog'] = 'Not sending: %s' % e
