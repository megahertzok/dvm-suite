"""Everything the web interface can do, independent of HTTP."""
import base64, io, json, os, re, secrets, shutil, tarfile, threading, time, traceback, urllib.parse
from . import board, diag, ekc, jobs, passkeys, vault, yamlform
from .base import HERE, UserError, _int, _text, both
from .events import Events, Tailer
from .feeds import Feeds
from .fleet import Fleet
from .groups import Groups
from .instances import Instances
from .console import Console
from .more import More
from .rest import DvmRest, RestError
from .services import Services

FILES = {'host': 'config.yml', 'fne': 'fne-config.yml', 'bridge': 'bridge-config.yml', 'patch': 'patch-config.yml'}
LISTS = ('rid_acl.dat', 'rid_alias.dat', 'peer_list.dat', 'talkgroup_rules.yml', 'iden_table.dat', 'adj_site_map.yml')
BACKUP = tuple(FILES.values()) + LISTS + ('key_container.ekc', 'vault.json')
CRYPTO_PW = 'master.crypto_container.password'
# Rekeying over IP uses a small private network that exists only inside the FNE.
IPNET, KMF_IP, KMF_PORT = '10.25.25.', '10.25.25.1', 64414


# settings DVM reads as hex text, and IDs it reads as decimal
HEX = ('nac', 'txNAC', 'netId', 'dmrNetId', 'sysId', 'siteId', 'rfssId', 'channelNo', 'rxChannelNo', 'tekKeyId', 'pSuperGroup', 'announcementGroup')
DEC = ('id', 'rsi', 'peerId', 'parrotOverrideSrcId', 'sourceId', 'destinationId', 'sourceTGID', 'destinationTGID', 'mmdvmGatewayId', 'channelId', 'defaultNetIdleTalkgroup')


class App(More, Fleet):
    def __init__(self, conf, logs, bindir, mode, run):
        self.conf, self.logs, self.run = conf, logs, run
        self.kek = self.salt = self.key_pw = None   # RAM only
        os.makedirs(conf, exist_ok=True); os.makedirs(logs, exist_ok=True); os.makedirs(run, mode=0o700, exist_ok=True)
        self.lock, self.public_port = threading.RLock(), 8445
        self.pk = passkeys.Store(conf, lambda path, text: self.write(os.path.basename(path), text, keep=False))
        self.settings = {}
        if os.path.exists(self.p('manager.json')):
            self.settings = json.load(open(self.p('manager.json')))
        self.groups = Groups(self)
        self.services = Services(mode, bindir, conf, run)
        self.jobs, self.cal = jobs.Jobs(mode, bindir, conf), None
        self.events = Events()
        self.instances, self.console = Instances(self), Console(self)
        self.events.unknown_file = os.path.join(logs, 'unidentified.txt')
        self.fne, self.host = DvmRest('The FNE'), DvmRest('dvmhost')
        self.tails = [Tailer(self.events, w, os.path.join(logs, w.upper() + '-*.log')) for w in FILES]
        self.feeds = Feeds(self)
        self.events.subs.append(self._on_event)
        self._live, self._live_at = {}, 0
        self._recover()
        for t in self.tails:
            t.start()
        self.feeds.start()

    # ---- files -----------------------------------------------------------
    def p(self, name):
        return os.path.join(self.conf, name)

    def write(self, name, data, keep=True):
        """Replace a file in one step, keeping the last 15 versions."""
        path = self.p(name)
        if isinstance(data, str):
            data = data.encode()
        with self.lock:
            if keep and os.path.exists(path):
                if open(path, 'rb').read() == data:
                    return
                hist = self.p('history'); os.makedirs(hist, mode=0o700, exist_ok=True)
                shutil.copy2(path, os.path.join(hist, '%s.%d' % (name, int(time.time() * 1000))))
                old = sorted(f for f in os.listdir(hist) if f.startswith(name + '.'))
                for f in old[:-15]:
                    os.remove(os.path.join(hist, f))
            fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'wb') as f:
                f.write(data); f.flush(); os.fsync(f.fileno())
            os.replace(path + '.new', path)

    # ---- key file password -------------------------------------------------
    def _recover(self):
        """If only this program restarted, the RAM copy still has the password."""
        try:
            t = open(os.path.join(self.run, 'fne-config.yml')).read()
        except OSError:
            return
        pw = yamlform.get(t, CRYPTO_PW)
        if pw and pw != vault.PLACEHOLDER and yamlform.get(t, 'master.crypto_container.enable'):
            self.key_pw = str(pw)

    def boot(self):
        """Start what this machine is set up to run."""
        if 'fne' in self.roles():
            self.render()
        for w in self.roles():
            if not self.services.status(w)['running']:
                self._try_service(w, 'start')
        self.instances.start_all()
        self.console.refresh()
        threading.Thread(target=self._minutes, daemon=True).start()

    def _minutes(self):
        """Housekeeping once a minute: queued rekeys are tried again on the timer."""
        while True:
            time.sleep(60)
            try:
                self.keep_trying()
            except Exception:
                traceback.print_exc()

    def signed_in(self, password):
        """Called with a password that has just been checked."""
        try:
            got = vault.unseal(open(self.p('vault.json')).read(), password)
        except OSError:
            got = None
            if not self.kek:
                self.salt = os.urandom(16)
                self.kek = vault.derive(password, self.salt)
            return
        if got:
            was = self.key_pw
            self.kek, self.salt, self.key_pw = got
            if was != self.key_pw and 'fne' in self.roles():
                self.render()
                self._try_service('fne', 'restart')

    def seal(self, password=None):
        if password is not None:
            self.salt = os.urandom(16)
            self.kek = vault.derive(password, self.salt)
        if self.key_pw:
            self.write('vault.json', vault.seal(self.kek, self.salt, self.key_pw), keep=False)

    def locked(self):
        return 'fne' in self.roles() and not self.key_pw

    def render(self):
        """Write the config dvmfne runs from into RAM. While locked the FNE still
        carries voice, it just cannot rekey."""
        t = self.read_conf('fne')
        if not t:
            return
        t = yamlform.set_many(t, {CRYPTO_PW: self.key_pw} if self.key_pw else
                              {'master.crypto_container.enable': False, 'master.kmf.enable': False})
        path = os.path.join(self.run, 'fne-config.yml')
        fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(t)
        os.replace(path + '.new', path)

    def save_settings(self):
        self.write('manager.json', json.dumps(self.settings, indent=1), keep=False)

    def read_conf(self, which):
        try:
            return open(self.p(FILES[which])).read()
        except OSError:
            return ''

    def roles(self):
        r = self.settings.get('role')
        return {'both': ('host', 'fne'), 'host': ('host',), 'fne': ('fne',)}.get(r, ())

    def connect(self):
        for which, cli, pre in (('fne', self.fne, 'system.'), ('host', self.host, 'network.')):
            t = self.read_conf(which)
            if t:
                g = lambda k: yamlform.get(t, pre + k)
                cli.configure(g('restAddress'), g('restPort'), str(g('restPassword')), bool(g('restSsl')))

    # ---- live state ------------------------------------------------------
    def live(self):
        with self.lock:
            if time.time() - self._live_at < 1.5:
                return self._live
            self.connect()
            out = {}
            if 'fne' in self.roles() and self.services.status('fne')['running']:
                try:
                    out['health'] = self.fne.get('/health').get('health', {})
                    out['peers'] = self.fne.get('/peer/query').get('peers', [])
                    out['stats'] = self.fne.get('/stats')
                except RestError as e:
                    out['fne_err'] = str(e)
            if 'host' in self.roles() and self.services.status('host')['running']:
                try:
                    out['host'] = self.host.get('/status')
                except RestError as e:
                    out['host_err'] = str(e)
                if 'fne' in self.roles():
                    me = yamlform.get(self.read_conf('host'), 'network.id')
                    out['host_linked'] = any(p.get('peerId') == me and p.get('connected') for p in out.get('peers') or [])
                else:
                    out['host_linked'] = None
            self._live, self._live_at = out, time.time()
            return out

    def overview(self):
        live = self.live()
        chain = []
        if 'host' in self.roles():
            chain += [dict(x, side='host') for x in diag.host_chain(self, live)]
        if 'fne' in self.roles():
            chain += [dict(x, side='fne') for x in diag.fne_chain(self, live)]
        names = {r['rid']: r['alias'] for r in self.radios_list()} if 'fne' in self.roles() else {}
        ev = self.events
        with ev.lock:
            calls = [dict(c, name=names.get(c['src'], '')) for c in list(ev.calls)[-12:][::-1]]
            quality = list(ev.quality)
        return dict(ekc=self.has_ekc(), locked=self.locked() and self.has_ekc(), role=self.settings.get('role'), name=self.settings.get('name', ''), chain=chain, audit=diag.audit(self),
                    services=self.service_map(), instances=self.instances.list(), calls=calls, quality=quality,
                    rekeys=ev.rekeys()[:4], names=names, peers=live.get('peers') or [], modem=(live.get('host') or {}).get('modem'),
                    host=live.get('host'), now=time.time())

    # ---- setup -----------------------------------------------------------
    def app_add(self, d):
        """Set up one more application on a machine that may already run others."""
        w, have = d.get('app'), self.roles()
        if w == 'ekc':
            if 'fne' not in have:
                raise UserError('DVM-EKC runs inside DVM-FNE. Add DVM-FNE first.')
            return self.ekc(True)
        if w not in ('fne', 'host'):
            raise UserError('Unknown application.')
        if w in have:
            raise UserError('That is already set up here.')
        return self.setup(dict(d, role='both' if have else w), parts=(w,))

    def app_remove(self, w):
        """Stops it and takes it off the menu. Its settings stay, so adding it again brings them back."""
        if w == 'ekc':
            return self.ekc(False)
        if w in ('bridge', 'patch'):
            for i in [i for i in self.instances.rows() if ('bridge' if i['kind'] != 'patch' else 'patch') == w]:
                self.instances.delete(i['id'])
            self.console.refresh()
            return
        if w not in self.roles():
            raise UserError('That is not set up here.')
        if w == 'fne' and self.instances.rows():
            raise UserError('The bridges, patches and console channels here log in to this FNE. Remove them first.')
        self._try_service(w, 'stop')
        left = [x for x in self.roles() if x != w]
        self.settings['role'] = left[0] if left else None
        self.save_settings(); self._live_at = 0

    def has_ekc(self):
        t = self.read_conf('fne') if 'fne' in self.roles() else ''
        return bool(t and yamlform.get(t, 'master.kmf.enable') and yamlform.get(t, 'master.crypto_container.enable'))

    def ekc(self, on):
        if on and self.locked():
            raise UserError('The key file is locked. Sign out, sign in with your password, then try again.')
        self.write('fne-config.yml', yamlform.set_many(self.read_conf('fne'), {'master.kmf.enable': on, 'master.crypto_container.enable': on}))
        self._try_service('fne', 'restart'); self._live_at = 0

    def setup(self, d, parts=None):
        role = d.get('role')
        if role not in ('both', 'host', 'fne'):
            raise UserError('Pick what this machine will run.')
        parts = parts or {'both': ('host', 'fne')}.get(role, (role,))
        if not d.get('license'):
            raise UserError('DVM needs you to accept its terms before dvmhost will start.')
        name = _text(d.get('name') or self.settings.get('name') or 'SITE1', 'Site name', r'[A-Za-z0-9_-]{1,16}')
        need = [w for w in parts if w not in self.jobs.installed()]
        if need:
            raise UserError('Install the programs first: ' + ', '.join(jobs.PROGRAMS[w] for w in need) + '.')
        tpl = lambda n: open(os.path.join(HERE, 'templates', n)).read()
        join = {}
        if parts == ('host',):
            join = dict(self.join_code(), address='127.0.0.1') if role == 'both' else self.parse_join(d.get('join') or '')
        link_pw = join.get('password') or secrets.token_hex(12)
        psk = join.get('psk') or secrets.token_hex(32).upper()
        out, ekc_on = {}, bool(d.get('ekc', True))
        if 'host' in parts:
            t = self.read_conf('host') or tpl('config.example.yml')
            t = yamlform.set_many(t, {
                'daemon': False, 'iAgreeNotToBeStupid': True, 'log.useSyslog': False, 'log.filePath': self.logs, 'log.fileRoot': 'HOST',
                'log.displayLevel': 0, 'network.id': _int(d.get('peerId', 100001), 1, 999999999, 'Site ID'),
                'network.address': join.get('address', '127.0.0.1'), 'network.port': join.get('port', 62031),
                'network.password': link_pw, 'network.encrypted': True, 'network.presharedKey': psk,
                'network.restEnable': True, 'network.restAddress': '127.0.0.1', 'network.restPort': 9991, 'network.restPassword': secrets.token_hex(16),
                'network.rpcPassword': secrets.token_hex(16),
                'network.updateLookups': True, 'protocols.dmr.enable': False, 'protocols.nxdn.enable': False, 'protocols.p25.enable': True,
                'protocols.p25.control.enable': False, 'protocols.p25.control.dedicated': False, 'system.identity': name,
                'system.duplex': False, 'system.fixedMode': True,
                'system.cwId.enable': False, 'system.config.channelId': 2, 'system.config.channelNo': 1,
                'system.iden_table.file': self.p('iden_table.dat'), 'system.radio_id.file': self.p('host_rid_acl.dat'),
                'system.radio_alias.file': self.p('rid_alias.dat'), 'system.talkgroup_id.file': self.p('host_talkgroup_rules.yml')})
            out['config.yml'] = t
            if not os.path.exists(self.p('host_talkgroup_rules.yml')):
                out['host_talkgroup_rules.yml'] = TG_EMPTY
            for f in ('rid_alias.dat', 'host_rid_acl.dat'):
                if not os.path.exists(self.p(f)):
                    out[f] = '# managed by DVM Manager\n'
        if 'fne' in parts:
            if self.locked() and os.path.exists(self.p('key_container.ekc')):
                raise UserError('The key file is locked. Sign out and back in, then run setup again.')
            self.key_pw = self.key_pw or secrets.token_hex(32)
            t = self.read_conf('fne') or tpl('fne-config.example.yml')
            t = yamlform.set_many(t, {
                'daemon': False, 'log.useSyslog': False, 'log.filePath': self.logs, 'log.fileRoot': 'FNE', 'log.displayLevel': 0,
                'iAgreeNotToBeStupid': True, 'master.password': link_pw, 'master.encrypted': True, 'master.presharedKey': psk,
                'master.allowDMRTraffic': True, 'master.allowNXDNTraffic': False,
                'master.kmf.enable': ekc_on, 'master.kmf.presharedKey': secrets.token_hex(32).upper(), 'master.kmf.otarPort': 0,
                'vtun.enable': False, 'vtun.digitalMode': 'p25', 'vtun.address': KMF_IP, 'vtun.netmask': '255.255.255.0', 'vtun.broadcast': IPNET + '255',
                'master.packetData.ipPool.startAddress': IPNET + '200', 'master.packetData.ipPool.endAddress': IPNET + '250',
                'master.crypto_container.enable': ekc_on, 'master.crypto_container.file': self.p('key_container.ekc'),
                CRYPTO_PW: vault.PLACEHOLDER, 'master.crypto_container.remoteAccessPassword': secrets.token_hex(16),
                'master.talkgroup_rules.file': self.p('talkgroup_rules.yml'), 'master.adj_site_map.file': self.p('adj_site_map.yml'),
                'system.identity': name + '-FNE', 'system.restEnable': True, 'system.restAddress': '127.0.0.1', 'system.restPort': 9990,
                'system.restPassword': secrets.token_hex(16), 'system.radio_id.file': self.p('rid_acl.dat'),
                'system.radio_alias.file': self.p('rid_alias.dat'), 'system.peer_acl.file': self.p('peer_list.dat')})
            # the example upstream FNE does not exist
            t = re.sub(r'(- name: MASTERFNE\n(?:\s*#.*\n)*\s*enable: )true', r'\1false', t)
            out['fne-config.yml'] = t
            if not os.path.exists(self.p('key_container.ekc')):
                out['key_container.ekc'] = ekc.dumps(ekc.empty(), self.key_pw)
            for f, body in (('rid_acl.dat', '# RID,Enabled,Alias,IP,CanRequestKeys,CanRekey,AllowedKIDs,\n'), ('rid_alias.dat', '# managed by DVM Manager\n'),
                            ('peer_list.dat', '# managed by DVM Manager\n'), ('talkgroup_rules.yml', TG_EMPTY), ('adj_site_map.yml', 'peers: []\n')):
                if not os.path.exists(self.p(f)) and f not in out:
                    out[f] = body
        if 'host' in parts:
            out['config.yml'], out['iden_table.dat'] = self._channel(out['config.yml'], d.get('channel') or {})
        for f, body in out.items():
            if body is not None:
                self.write(f, body)
        self.settings.update(role=role, name=name)
        self.settings.pop('plan', None)
        self.save_settings()
        if 'fne' in parts:
            self.seal()
        for w in ('fne', 'host'):
            if w in parts:
                self._try_service(w, 'restart')
        self._live_at = 0

    def service_map(self):
        """Every program here and whether it runs. The bridge and the patch count as running when any of theirs does."""
        out = {w: self.services.status(w) for w in self.roles()}
        for k in self.instances.kinds():
            mine = [i for i in self.instances.list() if ('bridge' if i['kind'] != 'patch' else 'patch') == k]
            run = sum(1 for i in mine if i['service']['running'])
            out[k] = dict(running=run > 0, state='%d of %d running' % (run, len(mine)), enabled=False, count=len(mine))
        return out

    def _try_service(self, w, a):
        if w in ('bridge', 'patch'):
            for i in self.instances.rows():
                if ('bridge' if i['kind'] != 'patch' else 'patch') == w:
                    self.instances.act(i['id'], a)
            return
        try:
            if w == 'fne' and a in ('start', 'restart'):
                self.render()
            self.services.act(w, a)
        except (RuntimeError, OSError) as e:
            raise UserError('Saved, but could not %s %s: %s' % (a, w, e))

    def join_code(self):
        t = self.read_conf('fne')
        g = lambda p: yamlform.get(t, p)
        return dict(port=g('master.port'), password=str(g('master.password')), psk=str(g('master.presharedKey')))

    def make_join(self, address):
        j = dict(self.join_code(), address=_text(address, 'Address', r'[A-Za-z0-9.-]{1,253}'))
        return 'DVM1.' + base64.urlsafe_b64encode(json.dumps(j).encode()).decode().rstrip('=')

    @staticmethod
    def parse_join(code):
        try:
            code = code.strip()
            assert code.startswith('DVM1.')
            b = code[5:]
            j = json.loads(base64.urlsafe_b64decode(b + '=' * (-len(b) % 4)))
            assert re.fullmatch(r'[A-Za-z0-9.-]{1,253}', j['address']) and re.fullmatch(r'[0-9A-Fa-f]{64}', j['psk'])
            assert 0 < int(j['port']) < 65536 and re.fullmatch(r'[\x21-\x7e]{1,64}', j['password']) and '"' not in j['password']
            return j
        except Exception:
            raise UserError('That join code is not valid. Copy the whole thing from the Network page of the FNE.')

    # ---- channel ---------------------------------------------------------
    def _channel(self, text, c):
        """mode 'bench': radios talk straight to the hotspot on one frequency.
        mode 'repeater': the board drives a repeater, or a V.24 station.
        mode 'link': hotspot acts like a radio on a repeater, so it transmits on
        the repeater's input and listens on its output."""
        def hz(v, name):
            try:
                f = round(float(v) * 1e6)
            except (TypeError, ValueError):
                raise UserError(name + ' must be a frequency in MHz.')
            if v24:
                if not 30e6 <= f <= 960e6:
                    raise UserError(name + ' must be a frequency in MHz.')
                return f      # a label here; the station is tuned by its own software
            if not (136e6 <= f <= 174e6 or 219e6 <= f <= 225e6 or 380e6 <= f <= 520e6 or 842e6 <= f <= 950e6):
                raise UserError(name + ' is outside what these boards and DVM support.')
            return f
        mode, v24 = c.get('mode', 'bench'), c.get('board') == 'v24'
        mode = 'repeater' if v24 else mode
        if mode not in ('bench', 'link', 'repeater'):
            raise UserError('Pick how the channel is used.')
        bench = mode == 'bench'
        tx = hz(c.get('tx'), 'Transmit frequency')
        rx = tx if bench else hz(c.get('rx'), 'Receive frequency')
        if not bench and rx == tx:
            raise UserError('Through a repeater, transmit and receive must be different.')
        nac = _text(c.get('nac') or '293', 'NAC', r'[0-9A-Fa-f]{1,3}').upper()
        port = _text(c.get('port') or '/dev/ttyAMA0', 'Serial port', r'/dev/[A-Za-z0-9_/.-]{1,60}')
        # DVM: tx = base + 6250 Hz x channel number; channel number is 1
        offset = 5.0 if bench else (rx - tx) / 1e6
        iden = ('# Written by DVM Manager. Channel id, base Hz, spacing kHz, receive offset MHz, bandwidth kHz\n'
                '2,%d,6.25,%.6f,12.5,\n' % (tx - 6250, offset))
        text = yamlform.set_many(text, {
            'system.config.nac': nac if not nac.isdigit() else int(nac) if nac[0] != '0' else nac, 'system.simplexSameFrequency': bench,
            'system.modem.protocol.type': 'null' if c.get('nomodem') else 'uart', 'system.modem.protocol.mode': 'dfsi' if v24 else 'air', 'system.duplex': mode == 'repeater',
            'system.modem.dfsi.fullDuplex': v24 and bool(c.get('repeat', True)), 'system.modem.dfsi.rtrt': bool(c.get('rtrt', True)),
            'system.modem.protocol.uart.port': port, 'system.modem.protocol.uart.speed': _int(c.get('speed', 115200), 9600, 921600, 'Port speed'),
            'system.modem.hotspot.rxTuning': _int(c.get('rxTuning', 0), -20000, 20000, 'Receive offset'),
            'system.modem.hotspot.txTuning': _int(c.get('txTuning', 0), -20000, 20000, 'Transmit offset'),
            'system.modem.txLevel': _int(c.get('txLevel', 50), 0, 100, 'Transmit level'),
            'system.modem.rxLevel': _int(c.get('rxLevel', 50), 0, 100, 'Receive level')})
        text = yamlform.set_many(text, {'system.modem.hotspot.rfPower': _int(c.get('power', 10), 1, 100, 'RF power')}, create=True)
        return text, iden

    def channel(self):
        t = self.read_conf('host')
        g = lambda p, d=None: yamlform.get(t, p, d)
        tx = rx = None
        try:
            row = next(l for l in open(self.p('iden_table.dat')) if l.strip() and not l.startswith('#')).split(',')
            tx = (int(row[1]) + 6250) / 1e6
            rx = tx if g('system.simplexSameFrequency') else tx + float(row[3])
        except (OSError, StopIteration, ValueError, IndexError):
            pass
        h = 'system.modem.hotspot.'
        return dict(mode='bench' if g('system.simplexSameFrequency') else 'repeater' if g('system.duplex') else 'link', board='v24' if g('system.modem.protocol.mode') == 'dfsi' else 'air',
                    repeat=g('system.modem.dfsi.fullDuplex'), rtrt=g('system.modem.dfsi.rtrt'), tx=tx, rx=rx and round(rx, 6), nac=str(g('system.config.nac')),
                    port=g('system.modem.protocol.uart.port'), speed=g('system.modem.protocol.uart.speed'), nomodem=g('system.modem.protocol.type') == 'null',
                    rxTuning=g(h + 'rxTuning'), txTuning=g(h + 'txTuning'), power=g(h + 'rfPower', 95), txLevel=int(g('system.modem.txLevel')),
                    rxLevel=int(g('system.modem.rxLevel')))

    def set_channel(self, c):
        text, iden = self._channel(self.read_conf('host'), c)
        self.write('iden_table.dat', iden)
        self.write('config.yml', text)
        self._try_service('host', 'restart')

    # ---- keys ------------------------------------------------------------
    def _ekc(self):
        pw = self.key_pw
        if not pw:
            raise UserError('The keys are locked. Sign out and back in to unlock them.')
        try:
            return ekc.loads(open(self.p('key_container.ekc'), 'rb').read(), pw), pw
        except OSError:
            return ekc.empty(), pw

    def keys_list(self):
        out = ekc.listing(self._ekc()[0])
        for k in out:
            k['groups'] = self.groups.of('keys', 'TEK:%d' % k['kid']) if k['kind'] == 'TEK' else []
        return out

    def _save_keys(self, root, pw):
        self.write('key_container.ekc', ekc.dumps(root, pw))
        self._reload('/reload-crypto')

    def _reload(self, path):
        if self.services.status('fne')['running']:
            for left in range(7, -1, -1):      # it takes a few seconds to answer after a restart
                try:
                    self.connect(); self.fne.get(path)
                    return
                except RestError as err:
                    e = err
                    if 'refused' not in str(e):
                        break
                    if left:
                        time.sleep(1)
            raise UserError('Saved, but the running FNE did not pick it up: %s' % e)

    def key_add(self, d):
        kind = d.get('kind')
        if kind not in ('TEK', 'UKEK'):
            raise UserError('Pick voice key or UKEK.')
        mat = re.sub(r'[\s:-]', '', d.get('key') or '') or secrets.token_hex(32)
        if not re.fullmatch(r'[0-9A-Fa-f]{64}', mat):
            raise UserError('An AES-256 key is exactly 64 characters, 0-9 and A-F.')
        kid = _int(d.get('kid'), 1, 65535, 'Key ID')
        sln = _int(d.get('sln'), 1, 65535, 'CKR / SLN')
        # P25 reserves 61440 and up for key encryption keys
        if kind == 'UKEK' and sln < 61440:
            raise UserError('A UKEK goes in CKR 61440 or higher.')
        if kind == 'TEK' and sln >= 61440:
            raise UserError('Voice keys go in CKR 61439 or lower.')
        with self.lock:
            root, pw = self._ekc()
            have = ekc.listing(root)
            rsi = _int(d.get('rsi'), 1, 9999999, 'Radio ID') if kind == 'UKEK' else None
            if kind == 'UKEK' and any(k['rsi'] == rsi for k in have):
                raise UserError('Radio %d already has a UKEK. Delete the old one first.' % rsi)
            if kind == 'TEK' and any(k['kind'] == 'TEK' and k['kid'] == kid and k['alg'] == ekc.AES256 for k in have):
                raise UserError('There is already a voice key with key ID %s.' % both(kid, 4))
            ekc.add(root, kind, _text(d.get('name') or ('UKEK %s' % rsi if rsi else 'Key %s' % both(kid, 4)), 'Name'), kid, sln, mat, rsi)
            self._save_keys(root, pw)
        return dict(key=mat.upper(), kcv=ekc.check_value(mat))

    def key_get(self, kind, index):
        root, _ = self._ekc()
        try:
            return ekc.material(root, kind, int(index))
        except (IndexError, TypeError, ValueError):
            raise UserError('That key is gone. Refresh the page.')

    def key_delete(self, kind, index, kcv):
        with self.lock:
            root, pw = self._ekc()
            k = next((k for k in ekc.listing(root) if k['kind'] == kind and k['index'] == index), None)
            if not k or k['kcv'] != kcv:
                raise UserError('The key list changed. Refresh and try again.')
            ekc.delete(root, kind, index)
            self._save_keys(root, pw)
            if kind == 'TEK':
                self.groups.drop('keys', 'TEK:%d' % k['kid'])

    def key_import(self, blob, password):
        try:
            root = ekc.loads(blob, password)
        except ekc.BadContainer as e:
            raise UserError(str(e))
        with self.lock:
            self._save_keys(root, self._ekc()[1])
        return len(ekc.listing(root))

    def key_export(self, password):
        if len(password or '') < 8:
            raise UserError('Use a password of at least 8 characters for the exported file.')
        return ekc.dumps(self._ekc()[0], password)

    # ---- radios ----------------------------------------------------------
    def _rid_rows(self):
        rows, head = [], []
        try:
            for ln in open(self.p('rid_acl.dat')):
                if ln.startswith('#'):
                    head.append(ln.rstrip('\n'))
                elif ln.strip():
                    c = (ln.strip().split(',') + [''] * 7)[:7]
                    if c[0].isdigit():
                        rows.append(c)
        except OSError:
            pass
        return head, rows

    def radios_list(self):
        try:
            keys = self.keys_list()
        except Exception:
            keys = []
        uk = {k['rsi']: k for k in keys if k['kind'] == 'UKEK'}
        teks = {k['kid'] for k in keys if k['kind'] == 'TEK' and k['alg'] == ekc.AES256}
        out, pend = [], self.pending()
        for c in self._rid_rows()[1]:
            rid, kids = int(c[0]), [int(x, 16) for x in c[6].split('|') if re.fullmatch(r'[0-9A-Fa-f]{1,4}', x)]
            k = uk.get(rid) or uk.get(0)
            todo = []
            if c[1] != '1':
                todo.append('Radio is disabled')
            if c[5] != '1':
                todo.append('Not allowed to rekey')
            if not k:
                todo.append('No UKEK')
            if not (teks & set(kids) if kids else teks):
                todo.append('No AES voice key it may have')
            seen = self.events.radios.get(rid, {})
            out.append(dict(rid=rid, enabled=c[1] == '1', alias=c[2], ip=c[3], canRequestKeys=c[4] == '1', canRekey=c[5] == '1', kids=kids,
                            ukek=k and k['kcv'], todo=todo, ready=not todo, last=seen.get('last'), what=seen.get('what'), peer=seen.get('peer'),
                            groups=self.groups.of('radios', rid), pending=pend.get(str(rid))))
        known = {r['rid'] for r in out}
        for rid, s in list(self.events.radios.items()):
            if rid not in known and rid > 0:
                out.append(dict(rid=rid, unknown=True, enabled=False, alias='', ip='', canRequestKeys=False, canRekey=False, kids=[], ukek=None,
                                todo=['Heard on the air, not in the list'], ready=False, last=s.get('last'), what=s.get('what')))
        return sorted(out, key=lambda r: r['rid'])

    def _save_rids(self, head, rows):
        rows.sort(key=lambda c: int(c[0]))
        self.write('rid_acl.dat', '\n'.join(head + [','.join(c) + ',' for c in rows]) + '\n')
        self._reload('/reload-rids')

    def radio_save(self, d):
        rid = _int(d.get('rid'), 1, 9999999, 'Radio ID')
        ip = _text(d.get('ip'), 'IP address', r'(\d{1,3}(\.\d{1,3}){3})?')
        kids = '|'.join('%04X' % _int(k, 1, 65535, 'Key ID') for k in d.get('kids') or [])
        b = lambda k: '1' if d.get(k) else '0'
        row = [str(rid), b('enabled'), _text(d.get('alias'), 'Name'), ip, b('canRequestKeys'), b('canRekey'), kids]
        with self.lock:
            head, rows = self._rid_rows()
            self._save_rids(head, [c for c in rows if int(c[0]) != rid] + [row])

    def radio_new(self, d):
        """One step: list the radio, clear it to rekey, make its own UKEK, and
        hand back what to type into the keyloader."""
        rid = _int(d.get('rid'), 1, 9999999, 'Radio ID')
        with self.lock:
            keys = self.keys_list()
            if any(k['kind'] == 'UKEK' and k['rsi'] == rid for k in keys):
                raise UserError('Radio %d already has a UKEK. Use "New UKEK" on that radio to replace it.' % rid)
            cur = next((c for c in self._rid_rows()[1] if int(c[0]) == rid), [''] * 7)
            alias = _text(d.get('alias') or cur[2], 'Name')
            kid = self._free_kid(keys)
            self.key_add(dict(kind='UKEK', name='UKEK ' + (alias or str(rid)), kid=kid, sln=61440, rsi=rid))
            self.radio_save(dict(rid=rid, alias=alias, ip=d.get('ip') or cur[3] or (self._free_ip() if self.over_ip() else ''), enabled=True, canRekey=True, canRequestKeys=cur[4] == '1', kids=d.get('kids') or []))
        return self.load_sheet(rid)

    @staticmethod
    def _free_kid(keys):
        used = {k['kid'] for k in keys}
        return next(k for k in range(0xF001, 0xFFFF) if k not in used)

    def over_ip(self):
        t = self.read_conf('fne')
        return bool(t and yamlform.get(t, 'vtun.enable') and yamlform.get(t, 'master.kmf.otarPort'))

    def _free_ip(self, rows=None):
        used = {c[3] for c in rows or self._rid_rows()[1]}
        ip = next((IPNET + str(n) for n in range(10, 200) if IPNET + str(n) not in used), None)
        if not ip:
            raise UserError('All 190 radio IP addresses are taken.')
        return ip

    def load_sheet(self, rid):
        k = next((k for k in self.keys_list() if k['kind'] == 'UKEK' and k['rsi'] == rid), None)
        if not k:
            raise UserError('That radio has no UKEK.')
        return dict(rid=rid, name=k['name'], key=self.key_get('UKEK', k['index']), kid=k['kid'], sln=k['sln'], kcv=k['kcv'],
                    kmf=yamlform.get(self.read_conf('fne'), 'master.kmf.rsi'),
                    over_ip=dict(kmf=KMF_IP, port=KMF_PORT, radio=next((c[3] for c in self._rid_rows()[1] if int(c[0]) == rid), '')) if self.over_ip() else None)

    def radio_newkek(self, rid):
        with self.lock:
            root, pw = self._ekc()
            keys = ekc.listing(root)
            for k in [k for k in keys if k['kind'] == 'UKEK' and k['rsi'] == rid][::-1]:
                ekc.delete(root, 'UKEK', k['index'])
            alias = next((c[2] for c in self._rid_rows()[1] if int(c[0]) == rid), '')
            ekc.add(root, 'UKEK', 'UKEK ' + (alias or str(rid)), self._free_kid(keys), 61440, secrets.token_hex(32), rid)
            self._save_keys(root, pw)
        return self.load_sheet(rid)

    def radio_retire(self, rid):
        """Lost or stolen: shut it out and destroy its UKEK."""
        with self.lock:
            head, rows = self._rid_rows()
            for c in rows:
                if int(c[0]) == rid:
                    c[1], c[4], c[5] = '0', '0', '0'
            self._save_rids(head, rows)
            root, pw = self._ekc()
            for k in [k for k in ekc.listing(root) if k['kind'] == 'UKEK' and k['rsi'] == rid][::-1]:
                ekc.delete(root, 'UKEK', k['index'])
            self._save_keys(root, pw)

    def radio_delete(self, rid):
        with self.lock:
            head, rows = self._rid_rows()
            self._save_rids(head, [c for c in rows if int(c[0]) != rid])
            self.groups.drop('radios', rid)
            self.cancel_rekey(rid)

    # ---- talkgroups, sites ------------------------------------------------
    def talkgroups(self):
        self.connect()
        return self.fne.get('/tg/query').get('tgs', [])

    def tg_save(self, d):
        tg = _int(d.get('tgid'), 1, 65535, 'Talkgroup')
        slot = _int(d.get('slot', 1), 1, 2, 'Slot')
        cur = next((t for t in self.talkgroups() if t['source']['tgid'] == tg and t['source']['slot'] == slot), None)
        body = cur or dict(config=dict(affiliated=False, inclusion=[], exclusion=[], rewrite=[], always=[], preferred=[], permittedRids=[]))
        for k in ('inclusion', 'exclusion', 'rewrite', 'always', 'preferred', 'permittedRids'):
            body['config'].setdefault(k, [])
        body.update(name=_text(d.get('name'), 'Name'), alias=_text(d.get('alias'), 'Description'), source=dict(tgid=tg, slot=slot))
        body['config'].update(active=bool(d.get('active', True)), parrot=bool(d.get('parrot')), strapping=_int(d.get('strapping', 0), 0, 2, 'Encryption'))
        if 'affiliated' in d:
            body['config']['affiliated'] = bool(d['affiliated'])
        for k in ('inclusion', 'exclusion', 'always', 'preferred', 'permittedRids'):
            if k in d:
                v = d[k]
                body['config'][k] = sorted({int(x) for x in v if str(x).isdigit()} if isinstance(v, list) else {int(x) for x in re.findall(r'\d{1,9}', str(v))})
        if 'rewrite' in d:
            v = d['rewrite']
            if isinstance(v, list):
                body['config']['rewrite'] = [dict(peerid=_int(x.get('peerid'), 1, 999999999, 'Site ID'), tgid=_int(x.get('tgid'), 1, 16777215, 'Talkgroup'), slot=_int(x.get('slot') or 1, 1, 2, 'Slot')) for x in v]
            else:
                body['config']['rewrite'] = [dict(peerid=int(a), tgid=int(b), slot=int(c or 1)) for a, b, c in re.findall(r'(\d{1,9})\s*:\s*(\d{1,8})(?:\s*:\s*([12]))?', str(v))]
        if body['config']['inclusion'] and body['config']['exclusion']:
            raise UserError('Pick either the sites that carry it or the sites that never do, not both.')
        self.fne.put('/tg/add', body)
        self.fne.get('/tg/commit')
        if 'groups' in d:
            self.groups.assign('talkgroups', ['%d:%d' % (tg, slot)], add=list(d['groups'] or []), remove=[g['id'] for g in self.groups.tree('talkgroups') if g['id'] not in (d['groups'] or [])])

    def tg_delete(self, d):
        self.connect()
        self.fne.put('/tg/delete', dict(tgid=_int(d.get('tgid'), 0, 16777215, 'Talkgroup'), slot=_int(d.get('slot'), 0, 2, 'Slot')))
        self.fne.get('/tg/commit')
        self.groups.drop('talkgroups', '%s:%s' % (d.get('tgid'), d.get('slot')))

    def network(self):
        t = self.read_conf('fne')
        g = lambda p: yamlform.get(t, p)
        h = self.read_conf('host') if 'host' in self.roles() else ''
        hg = lambda p, d: yamlform.get(h, p, d) if h else None
        out = dict(kmf=dict(enable=g('master.kmf.enable') and g('master.crypto_container.enable'), rsi=g('master.kmf.rsi'), warmStart=g('master.kmf.warmStart'),
                            changeover=g('master.kmf.changeoverAfterRekey'), endNull=yamlform.get(t, 'master.kmf.nullAfterUpdate', True), debug=g('master.kmf.debug'), overIp=self.over_ip(), ip=KMF_IP, ipPort=KMF_PORT,
                            responseTimeout=yamlform.get(t, 'master.kmf.responseTimeout', 30), attempts=yamlform.get(t, 'master.kmf.attempts', 3),
                            # dvmhost's side of it, when this machine is the site
                            leadInMs=hg('protocols.p25.data.leadInMs', 250), resendWait=hg('protocols.p25.data.resendWait', 12), resendAttempts=hg('protocols.p25.data.resendAttempts', 4), resendWhole=hg('protocols.p25.data.resendWhole', False),
                            retryMinutes=self.settings.get('retryMinutes', 10), retryMax=self.settings.get('retryMax', 48)), port=g('master.port'),
                   encrypted=g('master.encrypted'), peers=self.live().get('peers') or [], stats=self.live().get('stats'), tgs=[], err='')
        try:
            out['tgs'] = self.talkgroups()
        except RestError as e:
            out['err'] = str(e)
        for t in out['tgs']:
            t['groups'] = self.groups.of('talkgroups', '%d:%d' % (t['source']['tgid'], t['source'].get('slot', 1)))
        out['sites'], out['trunking'], out['groups'] = self.sites(), self.trunking(), self.groups.tree('talkgroups')
        return out

    def set_kmf(self, d):
        b = lambda k: bool(d.get(k))
        ip = b('enable') and b('overIp')
        if ip and not os.path.exists('/dev/net/tun'):
            raise UserError('This machine has no tunnel driver, so it cannot rekey over IP. Run the installer again, then retry.')
        if ip:
            with self.lock:
                head, rows = self._rid_rows()
                for c in rows:
                    if not c[3].startswith(IPNET):
                        c[3] = self._free_ip(rows)
                self._save_rids(head, rows)
        self.write('fne-config.yml', yamlform.set_many(self.read_conf('fne'), {
            'vtun.enable': ip, 'vtun.digitalMode': 'p25', 'vtun.address': KMF_IP, 'vtun.netmask': '255.255.255.0', 'vtun.broadcast': IPNET + '255',
            'master.packetData.ipPool.startAddress': IPNET + '200', 'master.packetData.ipPool.endAddress': IPNET + '250', 'master.kmf.otarPort': KMF_PORT if ip else 0,
            'master.kmf.enable': b('enable'), 'master.crypto_container.enable': b('enable'), 'master.kmf.rsi': _int(d.get('rsi'), 1, 9999999, 'KMF ID'),
            'master.kmf.warmStart': b('warmStart'), 'master.kmf.changeoverAfterRekey': b('changeover'), 'master.kmf.nullAfterUpdate': b('endNull'), 'master.kmf.debug': b('debug'),
            'master.kmf.responseTimeout': _int(d.get('responseTimeout', 30), 5, 300, 'Wait for the radio'), 'master.kmf.attempts': _int(d.get('attempts', 3), 1, 10, 'Attempts')},
            create=True))     # nullAfterUpdate, responseTimeout and attempts are newer than some installed files
        # how the page keeps trying on its own
        self.settings['retryMinutes'] = _int(d.get('retryMinutes', 10), 1, 1440, 'Minutes between tries')
        self.settings['retryMax'] = _int(d.get('retryMax', 48), 1, 1000, 'Tries')
        self.save_settings()
        self._try_service('fne', 'restart')
        if 'host' in self.roles() and 'leadInMs' in d:
            # older files have no data section; give them one
            text = yamlform.ensure_section(self.read_conf('host'), 'protocols.p25.data')
            self.write('config.yml', yamlform.set_many(text, {
                'protocols.p25.data.leadInMs': _int(d.get('leadInMs', 250), 0, 2000, 'Lead-in'), 'protocols.p25.data.resendWait': _int(d.get('resendWait', 12), 0, 120, 'Wait before resending'),
                'protocols.p25.data.resendAttempts': _int(d.get('resendAttempts', 4), 0, 20, 'Resend attempts'), 'protocols.p25.data.resendWhole': b('resendWhole')}, create=True))
            self._try_service('host', 'restart')

    # ---- settings, raw files, history -------------------------------------
    def _which(self, which):
        """(program, file, instance or None). 'fne', 'host', or 'bridge:<id>' / 'patch:<id>' for one instance."""
        if which in ('fne', 'host'):
            return which, FILES[which], None
        kind, _, iid = str(which).partition(':')
        i = self.instances.get(iid) if kind in ('bridge', 'patch') and iid else None
        if not i:
            raise UserError('Unknown program.')
        return kind, os.path.basename(self.instances.conf(i)), i

    def settings_form(self, which):
        prog, name, inst = self._which(which)
        try:
            text = open(self.p(name)).read()
        except OSError:
            text = ''
        out = [i for i in yamlform.parse(text) if i['path'] != CRYPTO_PW]
        for i in out:
            leaf = i['path'].split('.')[-1]
            i['base'] = 16 if prog != 'fne' and leaf in HEX else 10 if leaf in DEC else 0
        return self.settings_meta(prog, out)

    def settings_save(self, which, changes):
        if CRYPTO_PW in changes:
            raise UserError('The key file password is managed for you and never stored in this file.')
        prog, name, inst = self._which(which)
        try:
            text = yamlform.set_many(open(self.p(name)).read(), changes)
        except (KeyError, ValueError) as e:
            raise UserError(str(e.args[0]))
        except OSError:
            raise UserError('That settings file is not there.')
        self.write(name, text)
        if inst:
            self.instances.act(inst['id'], 'restart')
        else:
            self._try_service(which, 'restart')

    def programs(self):
        """What the settings and file pages can open: the programs here, then each bridge and patch."""
        out = [dict(which=w, name=jobs.PROGRAMS[w].replace('dvm', 'DVM-').replace('fne', 'FNE').replace('host', 'Host')) for w in self.roles()]
        out += [dict(which='%s:%s' % ('bridge' if i['kind'] != 'patch' else 'patch', i['id']), name=i['name']) for i in self.instances.rows()]
        return out

    def file_names(self):
        mine = [os.path.basename(self.instances.conf(i)) for i in self.instances.rows()]
        return [f for f in (FILES['host'], FILES['fne']) + tuple(mine) + LISTS if os.path.exists(self.p(f))]

    def file_get(self, name):
        if name not in self.file_names():
            raise UserError('No such file.')
        hist = self.p('history')
        vers = sorted((f for f in os.listdir(hist) if re.fullmatch(re.escape(name) + r'\.\d+', f)), reverse=True) if os.path.isdir(hist) else []
        return dict(text=open(self.p(name)).read(), versions=[int(v.rsplit('.', 1)[1]) for v in vers])

    def file_save(self, name, text):
        if name not in self.file_names():
            raise UserError('No such file.')
        if name.endswith('.yml'):
            bad = yamlform.check(text)
            if bad:
                raise UserError(bad)
        if name == 'fne-config.yml':
            try:
                text = yamlform.set_many(text, {CRYPTO_PW: vault.PLACEHOLDER})
            except KeyError:
                raise UserError('The crypto_container password line is missing. Put it back; its value is filled in for you.')
        self.write(name, text)
        mine = [i for i in self.instances.rows() if os.path.basename(self.instances.conf(i)) == name]
        if mine:
            self.instances.act(mine[0]['id'], 'restart')
        elif name == 'config.yml':
            self._try_service('host', 'restart')
        elif name == 'fne-config.yml':
            self._try_service('fne', 'restart')
        elif name == 'iden_table.dat' and 'host' in self.roles():
            self._try_service('host', 'restart')
        elif 'fne' in self.roles() and name in ('rid_acl.dat', 'talkgroup_rules.yml', 'peer_list.dat'):
            self._reload({'rid_acl.dat': '/reload-rids', 'talkgroup_rules.yml': '/reload-tgs', 'peer_list.dat': '/reload-peers'}[name])

    def file_version(self, name, ver):
        if name not in self.file_names():
            raise UserError('No such file.')
        try:
            return open(os.path.join(self.p('history'), '%s.%d' % (name, int(ver)))).read()
        except (OSError, ValueError):
            raise UserError('That version is gone.')

    # ---- backup ----------------------------------------------------------
    def backup(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as t:
            for f in BACKUP:
                if os.path.exists(self.p(f)):
                    t.add(self.p(f), f)
        return buf.getvalue()

    def restore(self, blob, parts, file_password=''):
        """parts: 'fne' moves the core to this machine; 'host' moves the site."""
        want = set()
        if 'fne' in parts:
            want |= {'fne-config.yml', 'vault.json', 'key_container.ekc', 'rid_acl.dat', 'rid_alias.dat', 'peer_list.dat', 'talkgroup_rules.yml', 'adj_site_map.yml'}
        if 'host' in parts:
            want |= {'config.yml', 'iden_table.dat'}
        got = {}
        try:
            with tarfile.open(fileobj=io.BytesIO(blob), mode='r:gz') as t:
                for m in t:
                    if m.isfile() and m.name in want and m.size < 2_000_000:
                        got[m.name] = t.extractfile(m).read()
        except (tarfile.TarError, OSError, EOFError):
            raise UserError('That is not a DVM Manager backup.')
        need = {'fne': 'fne-config.yml', 'host': 'config.yml'}
        for p_ in parts:
            if need[p_] not in got:
                raise UserError('The backup has no %s settings in it.' % p_)
        if 'fne' in parts:
            opened = vault.unseal(got.pop('vault.json', b'{"salt":"","nonce":"AAAAAAAAAAAAAAAA","data":""}'), file_password)
            if not opened:
                raise UserError('That is not the sign-in password that was in use when this backup was made.')
            self.key_pw = opened[2]
            self.seal()
        fix = {'fne-config.yml': {'log.filePath': self.logs, 'master.crypto_container.file': self.p('key_container.ekc'),
                                  'master.talkgroup_rules.file': self.p('talkgroup_rules.yml'), 'master.adj_site_map.file': self.p('adj_site_map.yml'),
                                  'system.radio_id.file': self.p('rid_acl.dat'), 'system.radio_alias.file': self.p('rid_alias.dat'), 'system.peer_acl.file': self.p('peer_list.dat')},
               'config.yml': {'log.filePath': self.logs, 'system.iden_table.file': self.p('iden_table.dat'), 'system.radio_id.file': self.p('host_rid_acl.dat'),
                              'system.radio_alias.file': self.p('rid_alias.dat'), 'system.talkgroup_id.file': self.p('host_talkgroup_rules.yml')}}
        for f, body in got.items():
            if f in fix:
                body = yamlform.set_many(body.decode(), fix[f])
            self.write(f, body)
        if 'host' in parts:
            for f, b in (('host_talkgroup_rules.yml', TG_EMPTY), ('host_rid_acl.dat', '# managed by DVM Manager\n'), ('rid_alias.dat', '# managed by DVM Manager\n')):
                if not os.path.exists(self.p(f)):
                    self.write(f, b)
        self.settings['role'] = 'both' if len(parts) == 2 else parts[0]
        self.save_settings()
        for w in parts:
            self._try_service(w, 'restart')

    def board_identify(self):
        """Needs the serial port to itself, so dvmhost is paused if it is up."""
        t = self.read_conf('host')
        port, speed = str(yamlform.get(t, 'system.modem.protocol.uart.port')), yamlform.get(t, 'system.modem.protocol.uart.speed')
        if not os.path.exists(port):
            raise UserError('Serial port %s does not exist. Check that the board is seated, and that the installer was run with --uart.' % port)
        with self.lock:
            was = self.services.status('host')['running']
            if was:
                self._try_service('host', 'stop')
            try:
                b = dict(board.probe(port, speed), port=port)
                self.settings['fw'] = dict(b, at=time.time()); self.save_settings()
                return dict(b, old=(self.fw() or {}).get('state') == 'old')
            except OSError as e:
                raise UserError('Could not open %s: %s.' % (port, e.strerror))
            finally:
                if was:
                    self._try_service('host', 'start')

    def set_suite(self, url):
        url = str(url or '').strip()
        if url and not re.fullmatch(r'https?://[A-Za-z0-9._~:/%-]{1,200}', url):
            raise UserError('That is not a web address.')
        self.settings['suite'] = url
        self.save_settings()

    def host_debug(self, on):
        self.connect()
        self.host.get('/p25/debug/%d/%d' % (int(on), int(on)))

    def go_remote(self, code):
        """Keep this machine as the site only, and point it at an FNE elsewhere."""
        j = self.parse_join(code)
        self.write('config.yml', yamlform.set_many(self.read_conf('host'), {
            'network.address': j['address'], 'network.port': int(j['port']), 'network.password': j['password'],
            'network.encrypted': True, 'network.presharedKey': j['psk']}))
        if 'fne' in self.roles():
            self._try_service('fne', 'stop')
        self.settings['role'] = 'host'; self.save_settings()
        self._try_service('host', 'restart')


TG_EMPTY = '''groupVoice:
  - name: Talkgroup 1
    alias: Main
    config:
      active: true
      affiliated: false
      parrot: false
      strapping: 0
      inclusion: []
      exclusion: []
      rewrite: []
      always: []
      preferred: []
      rid_permitted: []
    source:
      tgid: 1
      slot: 1
'''
