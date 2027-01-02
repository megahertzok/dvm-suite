"""The dispatch console: talkgroups in the browser, with a PTT.

Each console channel is a dvmbridge of its own (see instances.py) that turns P25 voice
into plain PCM over UDP on this machine and back. This module carries that audio between
the bridges and browsers over a WebSocket, 160 samples (20 ms at 8 kHz, 16-bit) at a time.

Frames from the bridge: 4-byte length, 320 bytes of PCM, 4-byte talkgroup, 4-byte radio ID.
Frames to the bridge: the same, with the console's own radio ID.

WebSocket, browser to here:  binary 0x02, channel number, PCM        talking
                             text {"ptt": n, "on": true|false}       button down or up
WebSocket, here to browser:  binary 0x01, channel number, 4-byte radio ID, PCM
                             text {"ev": "call", ...} and {"ev": "channels", ...}
"""
import base64, hashlib, json, os, select, socket, struct, threading, time
from .base import UserError, _int

SAMPLES, PCM = 160, 320
WS_MAGIC = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


class WebSocket:
    """Just enough of RFC 6455 for one browser."""

    def __init__(self, sock, rfile=None):
        self.sock, self.rfile, self.out = sock, rfile, threading.Lock()
        self.sock.settimeout(None)

    @staticmethod
    def accept_key(key):
        return base64.b64encode(hashlib.sha1(key.encode() + WS_MAGIC).digest()).decode()

    def _read(self, n):
        if self.rfile is not None:          # bytes the HTTP server already buffered come first
            buf = self.rfile.read(n)
            if len(buf) < n:
                raise ConnectionError('closed')
            return buf
        buf = b''
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError('closed')
            buf += chunk
        return buf

    def recv(self):
        """(opcode, payload). Answers pings itself; returns (8, b'') when the browser leaves."""
        while True:
            h = self._read(2)
            op, n = h[0] & 0x0F, h[1] & 0x7F
            masked = bool(h[1] & 0x80)
            if n == 126:
                n = struct.unpack('>H', self._read(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._read(8))[0]
            if n > 1 << 20:
                raise ConnectionError('frame too large')
            mask = self._read(4) if masked else b''
            data = self._read(n)
            if masked:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 9:
                self.send(data, 10)
                continue
            if op == 10:
                continue
            if op == 8:
                try:
                    self.send(b'', 8)
                except OSError:
                    pass
                return 8, b''
            return op, data

    def send(self, data, op=2):
        if isinstance(data, str):
            data, op = data.encode(), 1
        n = len(data)
        head = bytes([0x80 | op]) + (bytes([n]) if n < 126 else b'\x7e' + struct.pack('>H', n) if n < 65536 else b'\x7f' + struct.pack('>Q', n))
        with self.out:
            self.sock.sendall(head + data)


class Console:
    def __init__(self, app):
        self.app, self.clients, self.lock = app, {}, threading.RLock()
        self.socks, self.talking, self.tx = {}, {}, {}
        self.events = []

    # ---- settings -----------------------------------------------------------
    def conf(self):
        return self.app.settings.setdefault('console', dict(srcId=0, name='Dispatch'))

    def channels(self):
        return [i for i in self.app.instances.rows() if i['kind'] == 'console']

    def view(self):
        c, now = self.conf(), time.time()
        chans = []
        for n, i in enumerate(self.channels()):
            t = self.talking.get(i['id'])
            chans.append(dict(n=n, id=i['id'], name=i.get('name'), tg=i.get('tg'), mode=i.get('mode'), key=i.get('key') or '', running=self.app.instances.status(i['id'])['running'],
                              talking=dict(src=t['src'], since=t['since']) if t and now - t['at'] < 0.5 else None, tx=self.tx.get(i['id'])))
        return dict(srcId=c.get('srcId') or 0, name=c.get('name') or 'Dispatch', channels=chans, installed='bridge' in self.app.jobs.installed(),
                    fne='fne' in self.app.roles() or bool(self.app.read_conf('host')), clients=len(self.clients))

    def save(self, d):
        """The console's own radio ID and name. Channels are added one at a time."""
        c = self.conf()
        c['srcId'] = _int(d.get('srcId'), 1, 16777215, 'Radio ID')
        c['name'] = str(d.get('name') or 'Dispatch').strip()[:32] or 'Dispatch'
        self.app.save_settings()
        for i in self.channels():
            if i.get('source') != c['srcId']:
                self.app.instances.save(dict(i, kind='console', source=c['srcId']))
        self.refresh()

    def channel_save(self, d):
        c = self.conf()
        if not c.get('srcId'):
            raise UserError('Give the console a radio ID first.')
        r = self.app.instances.save(dict(kind='console', id=d.get('id') or '', name=d.get('name') or '', tg=d.get('tg'), source=c['srcId'], mode=d.get('mode') or 'p25', key=d.get('key') or '',
                                         rxGain=d.get('rxGain') or 1, txGain=d.get('txGain') or 1))
        self.refresh()
        return r

    def channel_delete(self, iid):
        self.app.instances.delete(iid)
        self.refresh()

    # ---- audio from the bridges -----------------------------------------------
    def refresh(self):
        """Open a listening socket for every channel that lacks one, drop the rest, and tell the browsers."""
        with self.lock:
            want = {i['id']: i for i in self.channels()}
            for iid in list(self.socks):
                if iid not in want or self.socks[iid][1] != want[iid]['port']:
                    try:
                        self.socks.pop(iid)[0].close()
                    except OSError:
                        pass
            for iid, i in want.items():
                if iid not in self.socks:
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    try:
                        s.bind(('127.0.0.1', int(i['port'])))
                    except OSError:
                        s.close(); continue
                    self.socks[iid] = (s, i['port'], i['port'] + 1)
                    threading.Thread(target=self._rx, args=(iid, s), daemon=True).start()
        self.broadcast(json.dumps(dict(ev='channels', **self.view())))

    def _rx(self, iid, s):
        while self.socks.get(iid, (None,))[0] is s:
            try:
                data, _ = s.recvfrom(2048)
            except OSError:
                return
            if len(data) < 4 + PCM + 8 or struct.unpack('>I', data[:4])[0] != PCM:
                continue
            pcm, src = data[4:4 + PCM], struct.unpack('>I', data[4 + PCM + 4:4 + PCM + 8])[0]
            now = time.time()
            with self.lock:
                n = next((k for k, i in enumerate(self.channels()) if i['id'] == iid), None)
                t = self.talking.get(iid)
                if not t or t['src'] != src or now - t['at'] > 0.5:
                    self.talking[iid] = t = dict(src=src, since=now, at=now)
                    self.broadcast(json.dumps(dict(ev='call', n=n, id=iid, src=src, on=True, at=now)))
                    threading.Thread(target=self._watch_end, args=(iid,), daemon=True).start()
                t['at'] = now
            if n is not None:
                self.broadcast(b'\x01' + bytes([n]) + struct.pack('>I', src) + pcm)

    def _watch_end(self, iid):
        while True:
            time.sleep(0.15)
            with self.lock:
                t = self.talking.get(iid)
                if not t:
                    return
                if time.time() - t['at'] > 0.4:
                    del self.talking[iid]
                    n = next((k for k, i in enumerate(self.channels()) if i['id'] == iid), None)
                    self.broadcast(json.dumps(dict(ev='call', n=n, id=iid, src=t['src'], on=False, seconds=round(t['at'] - t['since'], 1))))
                    return

    def broadcast(self, data):
        for ws in list(self.clients):
            try:
                ws.send(data)
            except OSError:
                self.clients.pop(ws, None)

    # ---- one browser ------------------------------------------------------------
    def serve(self, ws, who):
        if not self.socks and self.channels():
            self.refresh()
        self.clients[ws] = who
        ws.send(json.dumps(dict(ev='channels', **self.view())))
        src = self.conf().get('srcId') or 0
        try:
            while True:
                op, data = ws.recv()
                if op == 8:
                    break
                if op == 2 and len(data) >= 2 + PCM and data[0] == 2:
                    chans = self.channels()
                    n = data[1]
                    if n < len(chans) and chans[n]['id'] in self.socks:
                        s, _, to = self.socks[chans[n]['id']]
                        s.sendto(struct.pack('>I', PCM) + data[2:2 + PCM] + struct.pack('>II', int(chans[n].get('tg') or 0), src), ('127.0.0.1', to))
                elif op == 1:
                    try:
                        d = json.loads(data)
                    except ValueError:
                        continue
                    if 'ptt' in d:
                        chans = self.channels()
                        n = int(d['ptt'])
                        if n < len(chans):
                            iid = chans[n]['id']
                            if d.get('on'):
                                self.tx[iid] = dict(by=who, since=time.time())
                            else:
                                self.tx.pop(iid, None)
                            self.broadcast(json.dumps(dict(ev='ptt', n=n, id=iid, on=bool(d.get('on')), by=who)))
        except (OSError, ConnectionError):
            pass
        finally:
            self.clients.pop(ws, None)
            for iid, t in list(self.tx.items()):
                if t.get('by') == who:
                    del self.tx[iid]
