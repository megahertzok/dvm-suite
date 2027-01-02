"""Bridges, patches and console channels: one process each.

DVM's bridge carries one talkgroup per process and its patch one pair, so more than
one means more than one process. DVM Manager runs these itself: it starts them at boot,
restarts one that dies, and stops them when it stops. Each has its own settings file,
<kind>-<id>.yml in /etc/dvm, and its own log, <KIND>-<id>-<date>.log.

Older versions ran a single bridge and patch as systemd units. Those are adopted here
on first start, under the ids 'bridge' and 'patch', and their units are stopped.
"""
import os, re, secrets, subprocess, threading, time
from . import yamlform
from .base import HERE, UserError, _int, _text

KINDS = {'bridge': 'dvmbridge', 'patch': 'dvmpatch', 'console': 'dvmbridge'}
MODES = {1: 'dmr', 2: 'p25', 3: 'analog', 4: 'nxdn'}
HOST = r'[A-Za-z0-9.-]{1,253}'
FIRST_PEER, FIRST_PORT = 100901, 34001
ALGO = {0x84: 'aes', 0x81: 'des', 0xAA: 'arc4'}     # DVM's names for the algorithms a key file can hold


def _kid(v):
    """Key IDs come from the page as hex text; DVM reads them as hex text too."""
    v = str(v or '').strip().upper().removeprefix('0X')
    if v and not re.fullmatch(r'[0-9A-F]{1,4}', v):
        raise UserError('A key ID is up to 4 hex digits.')
    return v.lstrip('0')


class Instances:
    def __init__(self, app):
        self.app, self.procs, self.wanted, self.lock = app, {}, set(), threading.RLock()
        self.sup = threading.Thread(target=self._supervise, daemon=True)

    # ---- the list ---------------------------------------------------------------
    def rows(self):
        return self.app.settings.setdefault('instances', [])

    def get(self, iid):
        i = next((i for i in self.rows() if i['id'] == iid), None)
        if not i:
            raise UserError('That bridge or patch is gone. Refresh the page.')
        return i

    def kinds(self):
        return tuple(k for k in ('bridge', 'patch') if any(i['kind'] == k for i in self.rows()))

    def list(self, kind=None):
        return [dict(i, service=self.status(i['id'])) for i in self.rows() if kind in (None, i['kind'])]

    def conf(self, i):
        return self.app.p('%s-%s.yml' % (KINDS[i['kind']][3:], i['id'])) if i['id'] not in ('bridge', 'patch') else self.app.p(i['id'] + '-config.yml')

    def _free(self, key, first, step=1):
        used = {int(i.get(key) or 0) for i in self.rows()}
        n = first
        while n in used or (key == 'port' and n + 1 in used):
            n += step
        return n

    # ---- running them -----------------------------------------------------------
    def status(self, iid):
        p = self.procs.get(iid)
        run = p is not None and p.poll() is None
        return dict(running=run, state='active' if run else 'stopped', exit=None if p is None or run else p.returncode)

    def start(self, i):
        with self.lock:
            self.wanted.add(i['id'])
            if self.status(i['id'])['running']:
                return
            prog = os.path.join(self.app.services.bindir, KINDS[i['kind']])
            if not os.path.exists(prog):
                raise UserError('%s is not installed. Add it under Applications.' % ('DVM-Bridge' if i['kind'] != 'patch' else 'DVM-Patch'))
            cmd = [prog, '-f', '-c', self.conf(i)]
            if i['kind'] == 'bridge' and i.get('audio') == 'card':
                cmd += ['-i', str(i.get('inDev') or 0), '-o', str(i.get('outDev') or 0)]
            self.procs[i['id']] = subprocess.Popen(cmd, cwd=self.app.conf, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self, iid):
        with self.lock:
            self.wanted.discard(iid)
            p = self.procs.get(iid)
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(8)
                except subprocess.TimeoutExpired:
                    p.kill(); p.wait()

    def act(self, iid, action):
        i = self.get(iid)
        if action not in ('start', 'stop', 'restart'):
            raise UserError('Unknown action.')
        if action in ('stop', 'restart'):
            self.stop(iid)
        if action in ('start', 'restart'):
            i['on'] = True; self.app.save_settings()
            self.start(i)
        else:
            i['on'] = False; self.app.save_settings()

    def start_all(self):
        self._adopt()
        for i in self.rows():
            if i.get('on', True) and os.path.exists(self.conf(i)):
                try:
                    self.start(i)
                except UserError:
                    pass
        if not self.sup.is_alive():
            self.sup.start()

    def stop_all(self):
        for iid in list(self.procs):
            self.stop(iid)

    def _supervise(self):
        """A process that dies comes back after a few seconds, unless it was stopped on purpose."""
        while True:
            time.sleep(5)
            for i in list(self.rows()):
                if i['id'] in self.wanted and not self.status(i['id'])['running']:
                    try:
                        self.procs.pop(i['id'], None); self.start(i)
                    except Exception:
                        pass

    def _adopt(self):
        """The single bridge and patch of older versions become instances."""
        old = self.app.settings.pop('extras', None)
        if old is None:
            return
        for w in old:
            t = self.app.read_conf(w)
            if not t:
                continue
            g = lambda k: yamlform.get(t, k)
            if w == 'bridge':
                i = dict(id='bridge', kind='bridge', name='Bridge on talkgroup %s' % g('network.destinationId'), on=True, peer=int(g('network.id') or FIRST_PEER), tg=g('network.destinationId'), source=g('network.sourceId'),
                         mode=MODES.get(g('system.txMode'), 'p25'), key=g('system.tek.tekKeyId') if g('system.tek.enable') else '', audio='card' if g('system.localAudio') else 'udp',
                         usrp=bool(g('system.udpUsrp')), sendAddress=g('system.udpSendAddress') or '127.0.0.1', sendPort=g('system.udpSendPort') or 34001, recvPort=g('system.udpReceivePort') or 32001,
                         rxGain=g('system.rxAudioGain') or 1.0, txGain=g('system.txAudioGain') or 1.0)
                try:
                    env = dict(re.findall(r'^(IN|OUT)=(\d+)$', open(self.app.p('bridge.env')).read(), re.M))
                    i.update(inDev=int(env.get('IN', 0)), outDev=int(env.get('OUT', 0)))
                except OSError:
                    pass
            else:
                i = dict(id='patch', kind='patch', name='Patch %s to %s' % (g('network.sourceTGID'), g('network.destinationTGID')), on=True, peer=int(g('network.id') or FIRST_PEER + 1), sourceTGID=g('network.sourceTGID'), destinationTGID=g('network.destinationTGID'),
                         twoWay=bool(g('network.twoWay')), mode=MODES.get(g('system.digiMode'), 'p25'), srcKey=g('network.srcTek.tekKeyId') if g('network.srcTek.enable') else '',
                         dstKey=g('network.dstTek.tekKeyId') if g('network.dstTek.enable') else '', reflector=bool(g('system.mmdvmP25Reflector')), gateway=bool(g('system.mmdvmDMRGateway')),
                         gwAddress=g('network.mmdvmGatewayAddress') or '127.0.0.1', gwPort=g('network.mmdvmGatewayPort') or 42020)
            self.rows().append(i)
            if self.app.services.mode != 'process':
                try:
                    self.app.services.act(w, 'stop')
                except Exception:
                    pass
        self.app.save_settings()

    # ---- making and changing one --------------------------------------------------
    def save(self, d):
        kind = d.get('kind')
        if kind not in KINDS:
            raise UserError('Pick a bridge or a patch.')
        prog = 'bridge' if kind != 'patch' else 'patch'
        if prog not in self.app.jobs.installed():
            raise UserError('Install %s first, under Applications.' % ('DVM-Bridge' if prog == 'bridge' else 'DVM-Patch'))
        iid = str(d.get('id') or '')
        cur = next((i for i in self.rows() if i['id'] == iid), None) if iid else None
        i = dict(cur or dict(id=iid or secrets.token_hex(3), kind=kind, on=True, peer=self._free('peer', FIRST_PEER)))
        i['name'] = _text(d.get('name') or '', 'Name')[:32] or i.get('name') or ''
        n = self.app._fne_login()
        ch = {'daemon': False, 'log.useSyslog': False, 'log.filePath': self.app.logs, 'log.fileRoot': '%s-%s' % (KINDS[kind][3:].upper(), i['id']), 'log.displayLevel': 0,
              'network.id': i['peer'], 'network.address': n['address'], 'network.port': n['port'], 'network.password': n['password'], 'network.encrypted': True,
              'network.presharedKey': n['psk'], 'system.identity': '%s-%s' % ({'bridge': 'BRG', 'patch': 'PCH', 'console': 'CON'}[kind], i['id'][:4].upper())}
        if n['kmf']:
            ch['network.kmfPresharedKey'] = n['kmf']
        mode = {v: k for k, v in MODES.items()}.get(d.get('mode') or i.get('mode') or 'p25')
        if not mode or kind == 'patch' and mode > 2:
            raise UserError('Pick a mode.')
        top = 16777215 if mode == 1 else 65535
        if kind == 'patch':
            a, b = _int(d.get('sourceTGID'), 1, top, 'From talkgroup'), _int(d.get('destinationTGID'), 1, top, 'To talkgroup')
            if a == b:
                raise UserError('Pick two different talkgroups.')
            if d.get('reflector') and mode != 2 or d.get('gateway') and mode != 1:
                raise UserError('The MMDVM reflector is for P25 and the MMDVM gateway is for DMR.')
            s, e = _kid(d.get('srcKey')), _kid(d.get('dstKey'))
            secure = bool(s or e)
            i.update(sourceTGID=a, destinationTGID=b, twoWay=bool(d.get('twoWay')), mode=MODES[mode], srcKey=s, dstKey=e, reflector=bool(d.get('reflector')), gateway=bool(d.get('gateway')),
                     gwAddress=_text(d.get('gwAddress') or '127.0.0.1', 'Gateway address', HOST), gwPort=_int(d.get('gwPort') or 42020, 1, 65535, 'Gateway port'))
            ch.update({'network.sourceTGID': a, 'network.destinationTGID': b, 'network.twoWay': i['twoWay'], 'system.digiMode': mode,
                       'network.srcTek.enable': bool(s), 'network.srcTek.tekKeyId': s or '0', 'network.dstTek.enable': bool(e), 'network.dstTek.tekKeyId': e or '0',
                       'system.mmdvmP25Reflector': i['reflector'], 'system.mmdvmDMRGateway': i['gateway'], 'network.mmdvmGatewayAddress': i['gwAddress'], 'network.mmdvmGatewayPort': i['gwPort']})
            if not i['name']:
                i['name'] = 'Patch %s to %s' % (a, b)
        else:
            k = _kid(d.get('key'))
            secure = bool(k)
            tg = _int(d.get('tg'), 1, top, 'Talkgroup')
            i.update(tg=tg, source=_int(d.get('source'), 1, 16777215, 'Radio ID'), mode=MODES[mode], key=k, rxGain=float(d.get('rxGain') or 1), txGain=float(d.get('txGain') or 1))
            if kind == 'console':
                # the console's own channel: plain PCM over UDP to this machine, with who is talking in every packet
                if 'port' not in i:
                    i['port'] = self._free('port', FIRST_PORT + 1000, 2)
                i.update(audio='udp', usrp=False, sendAddress='127.0.0.1', sendPort=i['port'], recvPort=i['port'] + 1)
            else:
                i.update(audio='card' if d.get('audio') == 'card' else 'udp', usrp=bool(d.get('usrp')), sendAddress=_text(d.get('sendAddress') or '127.0.0.1', 'Send address', HOST),
                         sendPort=_int(d.get('sendPort') or 34001, 1, 65535, 'Send port'), recvPort=_int(d.get('recvPort') or 32001, 1, 65535, 'Receive port'),
                         inDev=_int(d.get('inDev') or 0, 0, 99, 'Input'), outDev=_int(d.get('outDev') or 0, 0, 99, 'Output'))
            udp = i['audio'] != 'card'
            ch.update({'network.destinationId': tg, 'network.sourceId': i['source'], 'system.txMode': mode, 'system.tek.enable': secure, 'system.tek.tekKeyId': k or '0',
                       'system.localAudio': not udp, 'system.udpAudio': udp, 'system.udpUsrp': i['usrp'], 'system.udpMetadata': kind == 'console', 'system.udpRTPFrames': False,
                       'system.udpSendAddress': i['sendAddress'], 'system.udpSendPort': i['sendPort'], 'system.udpReceivePort': i['recvPort'], 'system.udpReceiveAddress': '127.0.0.1' if kind == 'console' else '0.0.0.0',
                       'system.rxAudioGain': i['rxGain'], 'system.txAudioGain': i['txGain']})
            if kind == 'console':
                ch.update({'network.overrideSourceIdFromUDP': True, 'network.resetCallForSourceIdChange': True, 'system.dropTimeMs': 250})
            if not i['name']:
                i['name'] = ('Talkgroup %d' if kind == 'console' else 'Bridge on talkgroup %d') % tg
        if secure and not n['kmf']:
            raise UserError('Encryption here needs DVM-FNE on this same machine, because that is where the keys are.')
        if secure:
            algs = {}
            try:
                algs = {k['kid']: k['alg'] for k in self.app.keys_list() if k['kind'] == 'TEK'}
            except Exception:
                pass
            for kid, path in ((i.get('key'), 'system.tek.tekAlgo'), (i.get('srcKey'), 'network.srcTek.tekAlgo'), (i.get('dstKey'), 'network.dstTek.tekAlgo')):
                if kid:
                    if algs and int(kid, 16) not in algs:
                        raise UserError('Key %s (%d) is not in the key file. Add it under Keys first.' % (kid, int(kid, 16)))
                    ch[path] = ALGO.get(algs.get(int(kid, 16)), 'aes')
        for other in self.rows():
            if other['id'] != i['id'] and other['kind'] == 'bridge' and i['kind'] == 'bridge' and other.get('audio') == 'udp' and i['audio'] == 'udp' and other.get('recvPort') == i['recvPort']:
                raise UserError('Another bridge already receives on port %d.' % i['recvPort'])
        try:
            t = open(self.conf(i)).read()
        except OSError:
            t = open(os.path.join(HERE, 'templates', prog + '-config.example.yml')).read()
        self.app.write(os.path.basename(self.conf(i)), yamlform.set_many(t, ch))
        with self.app.lock:
            if cur:
                cur.clear(); cur.update(i)
            else:
                self.rows().append(i)
            self.app.save_settings()
            # the FNE must know it: always when only listed machines may connect, and whenever it needs keys
            if 'fne' in self.app.roles() and (secure or yamlform.get(self.app.read_conf('fne'), 'system.peer_acl.enable')):
                head, rows = self.app._peer_rows()
                if not any(c[0] == str(i['peer']) and (c[4] == '1' or not secure) for c in rows):
                    self.app._save_peers(head, [c for c in rows if c[0] != str(i['peer'])] + [[str(i['peer']), '', '0', i['name'][:16], '1' if secure else '0', '0', '0', '0', '4', '40000', '0', '1']])
        self.stop(i['id'])
        if i.get('on', True):
            self.start(i)
        self.app._live_at = 0
        return dict(id=i['id'])

    def delete(self, iid):
        i = self.get(iid)
        self.stop(iid)
        with self.app.lock:
            self.app.settings['instances'] = [x for x in self.rows() if x['id'] != iid]
            self.app.save_settings()
            head, rows = self.app._peer_rows()
            if any(c[0] == str(i['peer']) for c in rows):
                self.app._save_peers(head, [c for c in rows if c[0] != str(i['peer'])])
        try:
            os.remove(self.conf(i))
        except OSError:
            pass
        self.app._live_at = 0
