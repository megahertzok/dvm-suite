"""The dispatch console: talkgroups in the browser, with a PTT.

Each console channel is a dvmbridge of its own (see instances.py) that turns P25 voice
into plain PCM over UDP on this machine and back. This module carries that audio between
the bridges and browsers over a WebSocket, 160 samples (20 ms at 8 kHz, 16-bit) at a time,
and keeps what a console needs besides audio: who is talking, who pressed which button,
emergencies, a history of calls, and the alert pages an administrator set up.

Frames from the bridge: 4-byte length, 320 bytes of PCM, 4-byte talkgroup, 4-byte radio ID.
Frames to the bridge: the same, with the console's own radio ID.

WebSocket, browser to here:  binary 0x02, channel number, PCM        talking on that channel
                             text {"ptt": [n, ...], "on": true|false, "what": "voice"|"tone"|"page"}
WebSocket, here to browser:  binary 0x01, channel number, 4-byte radio ID, PCM
                             text {"ev": "hello", "me": id, ...view}   first
                                  {"ev": "call", n, src, on, ...}
                                  {"ev": "ptt", n, on, by, name, what}
                                  {"ev": "emergency", tg, src, n, on, ack}  on: the radio's alarm stands; ack: who acknowledged it
                                  {"ev": "channels", ...view}         when the list changes
"""
import base64, collections, hashlib, itertools, json, re, socket, struct, threading, time
from .base import UserError, _int, _text

SAMPLES, PCM = 160, 320
WS_MAGIC = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
# Motorola Quik-Call II reed frequencies, for two-tone pages. Code plans name them by group and letter.
QC2 = [288.5, 296.5, 304.7, 313.0, 321.7, 330.5, 339.6, 349.0, 358.6, 368.5, 378.6, 389.0, 399.8, 410.8, 422.1, 433.7, 445.7, 457.9, 470.5, 483.5, 496.8, 510.5, 524.6, 539.0,
       553.9, 569.1, 584.8, 600.9, 617.4, 634.5, 651.9, 669.9, 688.3, 707.3, 726.8, 746.8, 767.4, 788.5, 810.2, 832.5, 855.5, 879.0, 903.2, 928.1, 953.7, 979.9, 1006.9, 1034.7,
       1063.2, 1092.4, 1122.5, 1153.4, 1185.2, 1217.8, 1251.4, 1285.8, 1321.2, 1357.6, 1395.0, 1433.4, 1472.9, 1513.5, 1555.2, 1598.0, 1642.0, 1687.2, 1733.7, 1781.5, 1830.5, 1881.0,
       1930.2, 1989.0, 2043.8, 2094.5, 2155.6, 2212.2, 2271.7, 2334.6, 2401.0, 2468.2, 2473.0, 2541.0, 2600.0, 2630.0, 2664.0, 2695.0, 2750.0, 2800.0, 2850.0, 2900.0, 2950.0, 3000.0]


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
        self.history, self.ids, self.alarms = collections.deque(maxlen=200), itertools.count(1), {}
        app.events.subs.append(self._on_event)

    # ---- settings -----------------------------------------------------------
    def conf(self):
        return self.app.settings.setdefault('console', dict(srcId=0, name='Dispatch', pages=[]))

    def channels(self):
        return [i for i in self.app.instances.rows() if i['kind'] == 'console']

    def _tgs(self):
        try:
            return [dict(tgid=t['source']['tgid'], slot=t['source'].get('slot', 1), name=t['name'], alias=t.get('alias', ''), strapping=t['config'].get('strapping', 0), active=t['config'].get('active', True))
                    for t in self.app.talkgroups()]
        except Exception:
            return []

    def _keys(self):
        try:
            return [dict(kid=k['kid'], name=k['name'], sln=k['sln']) for k in self.app.keys_list() if k['kind'] == 'TEK']
        except Exception:
            return []

    def view(self):
        c, now = self.conf(), time.time()
        chans = []
        for n, i in enumerate(self.channels()):
            t = self.talking.get(i['id'])
            chans.append(dict(n=n, id=i['id'], name=i.get('name'), tg=i.get('tg'), mode=i.get('mode'), key=i.get('key') or '', running=self.app.instances.status(i['id'])['running'],
                              talking=dict(src=t['src'], since=t['since']) if t and now - t['at'] < 0.5 else None, tx=self.tx.get(i['id']), alarm=self.alarms.get(i['id'])))
        patches = [dict(id=p['id'], name=p['name'], a=p['sourceTGID'], b=p['destinationTGID'], running=self.app.instances.status(p['id'])['running'])
                   for p in self.app.instances.rows() if p['kind'] == 'patch' and p.get('byConsole')]
        return dict(srcId=c.get('srcId') or 0, name=c.get('name') or 'Dispatch', channels=chans, pages=c.get('pages') or [], patches=patches,
                    talkgroups=self._tgs(), keys=self._keys(), installed='bridge' in self.app.jobs.installed(), patchable='patch' in self.app.jobs.installed(),
                    fne='fne' in self.app.roles(), clients=len(self.clients), history=list(self.history)[-100:], qc2=QC2)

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
        """A channel is one of the FNE's talkgroups, picked from the list, with one of the voice keys or none."""
        c = self.conf()
        if not c.get('srcId'):
            raise UserError('Give the console a radio ID first.')
        tgid = _int(d.get('tg'), 1, 65535, 'Talkgroup')
        tgs = self._tgs()
        tg = next((t for t in tgs if t['tgid'] == tgid), None)
        if tgs and not tg:
            raise UserError('Talkgroup %d is not on this FNE. Add it under Talkgroups and sites first.' % tgid)
        key = str(d.get('key') or '').strip().upper().removeprefix('0X').lstrip('0')
        keys = self._keys()
        if key:
            if not re.fullmatch(r'[0-9A-F]{1,4}', key):
                raise UserError('Pick a key from the list.')
            if keys and int(key, 16) not in [k['kid'] for k in keys]:
                raise UserError('That key is not under Keys.')
        if tg and tg['strapping'] == 1 and not key:
            raise UserError('%s is encrypted only. Pick its key, or the FNE drops everything the console says.' % tg['name'])
        if tg and tg['strapping'] == 2 and key:
            raise UserError('%s is clear only. Leave the key out.' % tg['name'])
        if any(i.get('tg') == tgid and i['id'] != (d.get('id') or '') for i in self.channels()):
            raise UserError('That talkgroup is already a channel.')
        r = self.app.instances.save(dict(kind='console', id=d.get('id') or '', name=d.get('name') or (tg['name'] if tg else ''), tg=tgid, source=c['srcId'],
                                         mode=d.get('mode') or 'p25', key=key, rxGain=d.get('rxGain') or 1, txGain=d.get('txGain') or 1))
        self.refresh()
        return r

    def channel_delete(self, iid):
        self.app.instances.delete(iid)
        self.alarms.pop(iid, None)
        self.refresh()

    def page_save(self, d):
        """An alert page: two tones in turn (Quik-Call II style), or one tone, with a name."""
        c = self.conf()
        pages = c.setdefault('pages', [])
        p = dict(id=str(d.get('id') or '') or '%x' % int(time.time() * 1000), name=_text(d.get('name'), 'Name')[:32],
                 a=float(_int(round(float(d.get('a') or 0) * 10), 2000, 35000, 'First tone, tenths of a hertz')) / 10,
                 b=float(_int(round(float(d.get('b') or 0) * 10), 0, 35000, 'Second tone, tenths of a hertz')) / 10,
                 aSec=float(_int(round(float(d.get('aSec') or 1) * 10), 1, 100, 'First tone, tenths of a second')) / 10,
                 bSec=float(_int(round(float(d.get('bSec') or 3) * 10), 0, 100, 'Second tone, tenths of a second')) / 10,
                 channels=[str(x) for x in (d.get('channels') or [])])
        if not p['name']:
            raise UserError('Give the page a name.')
        pages[:] = [x for x in pages if x['id'] != p['id']] + [p]
        self.app.save_settings()
        self.refresh()
        return dict(id=p['id'])

    def page_delete(self, pid):
        c = self.conf()
        c['pages'] = [x for x in c.get('pages', []) if x['id'] != str(pid)]
        self.app.save_settings()
        self.refresh()

    def patch(self, d):
        """Tie two channels' talkgroups together with a DVM-Patch made for the console, until unpatched."""
        chans = {i['id']: i for i in self.channels()}
        a, b = chans.get(str(d.get('a'))), chans.get(str(d.get('b')))
        if not a or not b or a is b:
            raise UserError('Pick two different channels.')
        if 'patch' not in self.app.jobs.installed():
            raise UserError('Install DVM-Patch under Applications first.')
        for p in self.app.instances.rows():
            if p['kind'] == 'patch' and {p.get('sourceTGID'), p.get('destinationTGID')} & {a['tg'], b['tg']}:
                raise UserError('%s is already in a patch. Unpatch it first.' % (a['name'] if a['tg'] in (p.get('sourceTGID'), p.get('destinationTGID')) else b['name']))
        r = self.app.instances.save(dict(kind='patch', name='%s + %s' % (a['name'], b['name']), mode='p25', sourceTGID=a['tg'], destinationTGID=b['tg'], twoWay=True,
                                         srcKey=a.get('key') or '', dstKey=b.get('key') or ''))
        for p in self.app.instances.rows():
            if p['id'] == r['id']:
                p['byConsole'] = True
        self.app.save_settings()
        self.refresh()
        return r

    def unpatch(self, pid):
        p = next((p for p in self.app.instances.rows() if p['id'] == str(pid) and p.get('byConsole')), None)
        if not p:
            raise UserError('That patch is gone.')
        self.app.instances.delete(p['id'])
        self.refresh()

    # ---- emergencies: the orange button ------------------------------------------
    # The radio's alarm is answered over the air by dvmhost itself, the moment it is heard; that is the
    # acknowledgment the radio waits for. What happens here is for the dispatcher: the alarm stays on
    # the screen until somebody acknowledges it (who and when go into the history), and is cleared by
    # the dispatcher or by the radio clearing its own emergency.
    def _alarm(self, iid):
        a = self.alarms.get(str(iid))
        if not a:
            raise UserError('There is no emergency on that channel.')
        return a

    def _chan(self, iid):
        return next(((n, i) for n, i in enumerate(self.channels()) if i['id'] == str(iid)), (None, {}))

    def ack_alarm(self, iid, who):
        a = self._alarm(iid)
        if not a.get('ack'):
            a.update(ack=who or 'dispatcher', ackAt=time.time())
            n, i = self._chan(iid)
            self.history.append(dict(at=time.time(), n=n, id=str(iid), tg=i.get('tg'), src=a['src'], emergency='ack', by=a['ack']))
        self.broadcast(json.dumps(dict(ev='emergency', id=str(iid), src=a['src'], on=True, ack=a['ack'])))
        return dict(alarm=a)

    def clear_alarm(self, iid, who=None):
        a = self.alarms.pop(str(iid), None)
        if a:
            n, i = self._chan(iid)
            self.history.append(dict(at=time.time(), n=n, id=str(iid), tg=i.get('tg'), src=a['src'], emergency='clear', by=who or 'dispatcher'))
        self.broadcast(json.dumps(dict(ev='emergency', id=str(iid), on=False)))

    def monitor(self, rid, seconds):
        """Radio monitor: the radio keys up on its own, so the dispatcher hears what is going on around it."""
        mult = max(1, min(3, (_int(seconds, 1, 30, 'Seconds') + 9) // 10))
        return self.app.radio_command(dict(command='monitor', rid=rid, txMult=mult))

    # ---- what the logs say: emergencies ----------------------------------------
    def _on_event(self, kind, d):
        if kind != 'emergency':
            return
        if d.get('cancel'):
            for iid, a in list(self.alarms.items()):
                if a['src'] == d['src']:
                    self.clear_alarm(iid, 'the radio')
            return
        for n, i in enumerate(self.channels()):
            if i.get('tg') == d.get('dst'):
                a = self.alarms.get(i['id'])
                if a and a['src'] == d['src'] and time.time() - a['at'] < 30:
                    a['at'] = time.time()
                    return
                self.alarms[i['id']] = dict(src=d['src'], at=time.time(), kind=d.get('kind') or 'alarm', site=d.get('site'))
                self.history.append(dict(at=time.time(), n=n, id=i['id'], tg=i.get('tg'), src=d['src'], emergency=True, kind=d.get('kind') or 'alarm'))
                self.broadcast(json.dumps(dict(ev='emergency', n=n, id=i['id'], tg=i.get('tg'), src=d['src'], on=True, kind=d.get('kind') or 'alarm')))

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

    def _n(self, iid):
        return next((k for k, i in enumerate(self.channels()) if i['id'] == iid), None)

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
                n = self._n(iid)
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
                    n = self._n(iid)
                    i = next((i for i in self.channels() if i['id'] == iid), {})
                    rec = dict(at=t['since'], n=n, id=iid, tg=i.get('tg'), src=t['src'], seconds=round(t['at'] - t['since'], 1))
                    self.history.append(rec)
                    self.broadcast(json.dumps(dict(ev='call', on=False, **rec)))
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
        me = next(self.ids)
        self.clients[ws] = dict(who=who, me=me)
        ws.send(json.dumps(dict(ev='hello', me=me, **self.view())))
        src = self.conf().get('srcId') or 0
        mine = set()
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
                        ns = [int(x) for x in (d['ptt'] if isinstance(d['ptt'], list) else [d['ptt']]) if 0 <= int(x) < len(chans)]
                        for n in ns:
                            iid = chans[n]['id']
                            if d.get('on'):
                                self.tx[iid] = dict(by=me, name=d.get('name') or who, since=time.time(), what=d.get('what') or 'voice')
                                mine.add(iid)
                            else:
                                if self.tx.get(iid, {}).get('by') == me:
                                    del self.tx[iid]
                                mine.discard(iid)
                            self.broadcast(json.dumps(dict(ev='ptt', n=n, id=iid, on=bool(d.get('on')), by=me, name=d.get('name') or who, what=d.get('what') or 'voice')))
        except (OSError, ConnectionError):
            pass
        finally:
            self.clients.pop(ws, None)
            for iid in list(mine):
                if self.tx.get(iid, {}).get('by') == me:
                    del self.tx[iid]
                    n = self._n(iid)
                    self.broadcast(json.dumps(dict(ev='ptt', n=n, id=iid, on=False, by=me)))
