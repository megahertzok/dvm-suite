"""App features beyond the FNE, radios and keys: installs, linked machines, the
bridge and patch, direct commands, calibration, feeds and access tokens."""
import hashlib, os, re, secrets, subprocess, time
from . import cal, control, jobs, yamlform
from .base import HERE, UserError, _int, _text, both

COLS = 12      # peer_list.dat: id, password, replica, alias, keys, inhibit, priority, jitter, frames, wait, phone, unit to unit
UP = ('name', 'enable', 'masterAddress', 'masterPort', 'password', 'peerId', 'encrypted', 'presharedKey', 'latitude', 'longitude', 'location', 'nakFallOver',
      'nakFallOverCount', 'packetDump', 'debug')
HOST = r'[A-Za-z0-9.-]{1,253}'
MODES = {1: 'dmr', 2: 'p25', 3: 'analog', 4: 'nxdn'}


def _kid(v):
    """DVM reads key IDs as hex text."""
    return (_text(v, 'Key ID', r'[0-9A-Fa-f]{0,4}').upper().lstrip('0')) or ''


def _num(h):
    return int(h) if h.isdigit() else h or 1


class More:
    cal_freq = None
    # ---- installing ----------------------------------------------------------
    def system_info(self):
        try:
            have = open(os.path.join(self.services.bindir, 'commit')).read().strip()
        except OSError:
            have = ''
        return dict(jobs.machine(), update=bool(have and have != jobs.BUILD), waiting=self.updates_waiting(have), release=jobs.RELEASE, installed=self.jobs.installed(), ekc=self.has_ekc(), role=self.settings.get('role'), extras=self.extras())

    # ---- updates -----------------------------------------------------------------
    def fw(self):
        """The hat's firmware: what it runs, what is here, and whether this page can flash it."""
        if 'host' not in self.roles():
            return None
        t = self.read_conf('host')
        if yamlform.get(t, 'system.modem.protocol.type') == 'null' or yamlform.get(t, 'system.modem.protocol.mode') == 'dfsi':
            return None
        f, port = jobs.firmware(), str(yamlform.get(t, 'system.modem.protocol.uart.port'))
        now = max(self.settings.get('fw') or {}, f.pop('last') or {}, key=lambda b: b.get('at', 0))
        text, day = now.get('text', ''), jobs.built(now.get('text'))
        state = {'dvm': 'old' if day and day < f.get('release', '') else 'ok', 'mmdvm': 'stock'}.get(now.get('kind'), 'unknown')
        why = ''
        if not jobs.machine()['pi'] or not re.fullmatch(r'/dev/(ttyAMA\d+|ttyS\d+|serial0)', port):
            why = 'This page can flash a hat on a Raspberry Pi\'s pins. Boards on USB need their own steps.'
        elif state == 'unknown':
            why = 'Check the board first, so it gets the right firmware.'
        elif '14.7456' not in text:
            why = 'This firmware is for boards with a 14.7456 MHz oscillator, and this board does not say it has one.'
        elif not re.search(r'MMDVM_HS_(Dual_)?Hat', text):
            why = 'There is no firmware here for this board.'
        return dict(f, text=text, kind=now.get('kind', ''), at=now.get('at'), day=day, state=state, why=why, dual='dual' in text.lower(), port=port)

    def updates_waiting(self, have):
        f = self.fw() or {}
        return sum((bool(have and have != jobs.BUILD), bool(jobs.manager_version()['check'].get('update')), f.get('state') in ('old', 'stock') and not f.get('why')))

    def updates(self):
        s, have = self.system_info(), ''
        try:
            have = open(os.path.join(self.services.bindir, 'commit')).read().strip()
        except OSError:
            pass
        new, touched = jobs.pending(have, s['installed']) if s['update'] else ([], [])
        ready, mine = jobs.ready_made(), jobs.changes()
        return dict(manager=dict(jobs.manager_version(), history=mine.get('manager', [])[:6]),
                    dvm=dict(update=s['update'], release=s['release'], installed=s['installed'], new=new, touched=touched, history=mine.get('programs', [])[:6],
                             ready=round(ready['size'] / 1e6, 1) if ready else None),
                    firmware=self.fw(), jobs=self.job_list())

    def job_list(self):
        """Each job's last run, without its log, for the strip at the top of every page."""
        out = {}
        for j in ('manager', 'install', 'firmware', 'check', 'uart', 'tunnel-on', 'tunnel-off'):
            s = self.jobs.status(j)
            if s['ran']:
                out[j] = {k: v for k, v in s.items() if k != 'log'}
        return out

    def status_strip(self):
        s = self.system_info()
        return dict(jobs=self.job_list(), update=s['update'], waiting=s['waiting'])

    def firmware_job(self, d):
        f = self.fw()
        if not f:
            raise UserError('There is no hotspot board on this machine.')
        if f['why'] and not (d.get('restore') and f['saved'] and f['state'] == 'unknown'):
            raise UserError(f['why'])
        if self.cal and self.cal.running():
            self.cal.done = None      # the flash job brings dvmhost back
            self.cal.stop()
        if d.get('restore'):
            if d['restore'] not in [x['file'] for x in f['saved']]:
                raise UserError('That saved copy is not here.')
            return self.job('firmware', ('restore', d['restore'], f['port']))
        return self.job('firmware', ('flash', 'MMDVM_HS_Dual_Hat' if d.get('dual') else 'MMDVM_HS_Hat', f['port']))

    def brief(self):
        """What a joined machine tells its DVM Center about itself. No secrets."""
        now, ev, sy = time.time(), self.events, self.system_info()
        with ev.lock:
            calls = [c for c in ev.calls if now - c['at'] < 3600]
            heard = sum(1 for x in ev.radios.values() if now - x.get('last', 0) < 3600)
            ber = ev.quality[-1]['ber'] if ev.quality else None
        bad = []
        if self.roles():
            bad = [c['title'] for c in self.overview()['chain'] if c['state'] == 'fail']
        return dict(ekc=self.has_ekc(), trust=bool(self.settings.get('trust_center')), waiting=sy['waiting'], version=jobs.manager_version()['date'], bad=bad[:4],
                    calls=len(calls), talking=sum(1 for c in calls if c.get('live')), heard=heard, ber=ber, name=self.settings.get('name') or os.uname().nodename, role=self.settings.get('role'), model=jobs.machine()['model'] or os.uname().machine,
                    services={w: self.services.status(w)['running'] for w in self.roles() + self.extras()}, installed=self.jobs.installed(),
                    locked=self.locked(), claimed='admin' in self.settings)

    @staticmethod
    def guides():
        d = os.path.join(HERE, 'guides')
        out = []
        for f in sorted(os.listdir(d)):
            if f.endswith('.md'):
                title, _, text = open(os.path.join(d, f)).read().partition('\n')
                out.append(dict(id=f[3:-3], title=title.lstrip('# ').strip(), text=text.strip()))
        return dict(guides=out)

    def report(self):
        """Grade this machine against the guides. Nothing private goes in: no keys,
        passwords, names, radio IDs or addresses."""
        sysi, out = self.system_info(), []
        add = lambda ok, text, guide, fix='': out.append(dict(state={True: 'pass', False: 'fail', None: 'not yet'}[ok], text=text, guide=guide, fix=fix))
        try:
            osn = re.search(r'PRETTY_NAME="(.*?)"', open('/etc/os-release').read()).group(1)
        except (OSError, AttributeError):
            osn = 'unknown'
        u = os.uname()
        add(u.machine in ('aarch64', 'x86_64'), '64-bit system (%s, %s)' % (osn, u.machine), 'install', 'Use the 64-bit version of the system.')
        need = self.roles()
        add(bool(need) or None, 'Set up as: ' + {'both': 'site and FNE', 'host': 'site only', 'fne': 'FNE only'}.get(self.settings.get('role'), 'nothing yet'), 'install', 'Finish setup.')
        for w in need + self.extras():
            add(w in sysi['installed'], jobs.PROGRAMS[w] + ' installed', 'install', 'Install it on the System page.')
            add(self.services.status(w)['running'], jobs.PROGRAMS[w] + ' running', 'troubleshoot', 'Start it on the System page, then read its log.')
        try:
            commit = open(os.path.join(self.services.bindir, 'commit')).read().strip()
        except OSError:
            commit = ''
        if need:
            add(commit == jobs.BUILD if commit else False, 'DVM build: ' + (commit[:8] or 'not built by DVM Manager'), 'install', 'Install it from the System page, so the DVM fixes are included.')
        chan = ''
        if 'host' in need:
            c = self.channel()
            chan = 'Channel: %s, transmit %s MHz, receive %s MHz, NAC %s, port %s' % ('V.24 station' if c['board'] == 'v24' else c['mode'], c['tx'], c['rx'], both(int(str(c['nac']), 16), 3), c['port'])
            if sysi['pi'] and 'ttyAMA' in str(c['port']):
                add(sysi['uart'] and not sysi['reboot'], 'Pi serial port is free for the board', 'install', 'Free it on the System page, then reboot.')
        if need:
            o = self.overview()
            where = dict(port='clean-voice', svc='troubleshoot', modem='clean-voice', link='network', rf='clean-voice', fne='troubleshoot', sites='network', data='first-rekey', kmf='keys', radio='first-rekey', rekey='first-rekey')
            for c in o['chain']:
                add({'ok': True, 'fail': False}.get(c['state']), '%s: %s' % (c['title'], c['detail']), where.get(c['id'], 'troubleshoot'), c['fix'])
            if o['quality']:
                b = o['quality'][-1]['ber']
                add(b <= 1, 'Last error rate %.1f%%' % b, 'clean-voice', 'Tune until it stays under 1%.')
            for a in o['audit']:
                add(False if a['state'] == 'fail' else None, a['text'], 'troubleshoot')
        if 'fne' in need:
            t = self.read_conf('fne')
            add(self.over_ip() or None, 'Rekeying over IP is ' + ('on' if self.over_ip() else 'off. Only needed if the radio uses a KMF IP address'), 'rekey-over-ip')
            add(yamlform.get(t, 'system.restAddress') == '127.0.0.1', 'DVM control port is closed to the network', 'troubleshoot', 'Set system.restAddress to 127.0.0.1 under Settings.')
        bad = [f for f in os.listdir(self.conf) if os.path.isfile(self.p(f)) and os.stat(self.p(f)).st_mode & 0o077]
        add(not bad, 'Settings and keys are private to DVM Manager', 'keys', 'These can be read by others: ' + ', '.join(bad))
        hide = lambda s: re.sub(r'\b\d{1,3}(\.\d{1,3}){3}\b', '[address]', re.sub(r'(?i)\b(radio|RID|llId|RSI|KMF ID)( = | )\d+', r'\1\2[id]', s))
        for r in out:
            if r['text'].startswith('Radios cleared') and r['state'] == 'pass':
                r['text'] = 'Radios cleared to rekey: %d' % len([x for x in self.radios_list() if x['ready']])
            r['text'], r['fix'] = hide(r['text']), hide(r['fix'])
        for host in {str(yamlform.get(self.read_conf('host'), 'network.address') or '')} - {'', '127.0.0.1'}:
            for r in out:
                r['text'] = r['text'].replace(host, '[address]')
        n = lambda s: len([r for r in out if r['state'] == s])
        L = ['DVM Manager deployment check', time.strftime('%Y-%m-%d %H:%M'), 'Hardware: ' + (sysi['model'] or u.machine), *([chan] if chan else []),
             '%d pass, %d fail, %d not yet' % (n('pass'), n('fail'), n('not yet')), '']
        for r in out:
            L.append('[%s] %s (guide: %s)' % (r['state'].upper(), r['text'], r['guide']) + ('\n    Fix: ' + r['fix'] if r['fix'] and r['state'] != 'pass' else ''))
        L += ['', 'Helping with this? Read manager/AGENTS.md in the repo first. Fix the first FAIL before the rest.']
        return dict(rows=out, text='\n'.join(L))

    def extras(self):
        return tuple(w for w in ('bridge', 'patch') if w in (self.settings.get('extras') or []))

    # ---- remote access ----------------------------------------------------------
    def remote(self):
        r = self.settings.get('remote') or {}
        on = False
        if self.services.mode != 'process':
            on = 'ActiveState=active' in subprocess.run(['systemctl', 'show', 'dvm-tunnel', '-p', 'ActiveState'], capture_output=True, text=True, timeout=10).stdout
        return dict(host=r.get('host', ''), on=bool(r.get('on')), up=on, saved=bool(r.get('saved')), port=self.public_port,
                    passkeys=[{k: x.get(k) for k in ('id', 'name', 'added', 'used')} for x in self.pk.all()])

    def remote_save(self, d):
        r = dict(self.settings.get('remote') or {})
        host = str(d.get('host') or '').strip().lower().removeprefix('https://').strip('/')
        if not re.fullmatch(r'(?=.{4,253}$)[a-z0-9-]+(\.[a-z0-9-]+)+', host) or re.fullmatch(r'[\d.]+', host):
            raise UserError('Enter the public name you set in Cloudflare, like radio.example.com.')
        typed = str(d.get('token') or '').strip()
        m = re.search(r'eyJ[A-Za-z0-9_=-]{40,}', typed)
        if not m and (typed or not r.get('saved')):
            raise UserError('Paste the tunnel token from Cloudflare. It starts with eyJ. The whole install command works too.')
        if m:
            self.write('tunnel.token', m[0] + '\n', keep=False)
        self.settings['remote'] = dict(host=host, on=True, saved=True)
        self.save_settings()
        self.job('tunnel-on')

    def remote_off(self):
        self.settings['remote'] = dict(self.settings.get('remote') or {}, on=False)
        self.save_settings()
        self.job('tunnel-off')

    def passkey_link(self):
        host = (self.settings.get('remote') or {}).get('host')
        if not host:
            raise UserError('Set up the public address first. A passkey belongs to that address.')
        return dict(link=self.pk.make_link(host, 'admin'))

    def install(self, d):
        want = self.jobs.installed() if d.get('update') else [w for w in d.get('want') or [] if w in jobs.PROGRAMS]
        if not want:
            raise UserError('Pick something to install.')
        self.job('install', want, bool(d.get('update')), bool(d.get('build')))
        if d.get('plan'):
            self.settings['plan'] = {k: d['plan'].get(k) for k in ('board', 'fne')}
            self.save_settings()

    def job(self, name, want=(), restart=False, build=False):
        if name not in jobs.JOBS:
            raise UserError('Unknown job.')
        if self.jobs.status(name)['running']:
            raise UserError('That is already running.')
        try:
            self.jobs.start(name, want, restart, build)
        except (RuntimeError, OSError, ValueError) as e:
            raise UserError('Could not start it: %s' % e)

    # ---- machines that log in to this FNE --------------------------------------
    def _peer_rows(self):
        head, rows = [], []
        for ln in open(self.p('peer_list.dat')):
            if ln.startswith('#'):
                head.append(ln.rstrip('\n'))
            elif ln.strip():
                c = (ln.strip().split(',') + [''] * COLS)[:COLS]
                if c[0].isdigit():
                    rows.append(c)
        return head, rows

    def _save_peers(self, head, rows):
        rows.sort(key=lambda c: int(c[0]))
        self.write('peer_list.dat', '\n'.join(head + [','.join(c) + ',' for c in rows]) + '\n')
        self._reload('/reload-peers')

    def _own_ids(self, which=('host', 'bridge', 'patch')):
        return {yamlform.get(self.read_conf(w), 'network.id') for w in which if self.read_conf(w)}

    def peers_get(self):
        out = []
        for c in self._peer_rows()[1]:
            f = lambda i, d='0': (c[i] or d) == '1'
            out.append(dict(peerId=int(c[0]), own_password=bool(c[1]), replica=f(2), alias=c[3], keys=f(4), inhibit=f(5), priority=f(6), jitter=f(7),
                            jitterFrames=int(c[8] or 4), jitterWait=int(c[9] or 40000), phone=f(10), unitToUnit=f(11, '1')))
        return dict(only=yamlform.get(self.read_conf('fne'), 'system.peer_acl.enable'), peers=out, upstream=self.upstream())

    def peer_save(self, d):
        pid = _int(d.get('peerId'), 1, 999999999, 'Site ID')
        b = lambda k: '1' if d.get(k) else '0'
        with self.lock:
            head, rows = self._peer_rows()
            old = next((c for c in rows if int(c[0]) == pid), None)
            pw = '' if d.get('shared') else _text(d.get('password'), 'Password') or (old[1] if old else '')
            row = [str(pid), pw, b('replica'), _text(d.get('alias'), 'Name'), b('keys'), b('inhibit'), b('priority'), b('jitter'),
                   str(_int(d.get('jitterFrames', 4), 2, 8, 'Jitter frames')), str(_int(d.get('jitterWait', 40000), 10000, 200000, 'Jitter wait')), b('phone'), b('unitToUnit')]
            self._save_peers(head, [c for c in rows if int(c[0]) != pid] + [row])

    def peer_delete(self, pid):
        if yamlform.get(self.read_conf('fne'), 'system.peer_acl.enable') and pid in self._own_ids():
            raise UserError('That is this machine. Removing it would cut off its own radio side.')
        with self.lock:
            head, rows = self._peer_rows()
            self._save_peers(head, [c for c in rows if int(c[0]) != pid])

    def peer_only(self, on):
        """Only listed machines may log in. Whatever is connected now is listed
        first, so turning this on never cuts off a working site."""
        if on:
            with self.lock:
                head, rows = self._peer_rows()
                now = {p['peerId'] for p in self.live().get('peers') or []} | self._own_ids()
                tools = self._own_ids(('bridge', 'patch'))
                rows += [[str(p), '', '0', '', '1' if p in tools else '0', '1', '0', '0', '4', '40000', '0', '1'] for p in now - {int(c[0]) for c in rows}]
                self._save_peers(head, rows)
        self.write('fne-config.yml', yamlform.set_many(self.read_conf('fne'), {'system.peer_acl.enable': bool(on)}))
        self._try_service('fne', 'restart')

    # ---- FNEs this one links up to ----------------------------------------------
    def _up_block(self):
        L = self.read_conf('fne').split('\n')
        a = next(i for i, l in enumerate(L) if re.match(r'peers:', l))
        b = next((i for i in range(a + 1, len(L)) if re.match(r'[A-Za-z]', L[i])), len(L))
        while b > a + 1 and (L[b - 1].startswith('#') or not L[b - 1].strip()):
            b -= 1
        return L, a, b

    def upstream(self, private=False):
        L, a, b = self._up_block()
        out = []
        for l in L[a + 1:b]:
            m = re.match(r'\s+(- )?([A-Za-z]\w*):\s+(.*)$', l)
            if m and m.group(1):
                out.append({})
            if m and out:
                out[-1][m.group(2)] = yamlform._typed(yamlform._split_comment(m.group(3))[0])[0]
        return out if private else [{k: v for k, v in p.items() if k not in ('password', 'presharedKey')} for p in out]

    def upstream_save(self, d):
        rows, i = self.upstream(True), d.get('index')
        have = isinstance(i, int) and 0 <= i < len(rows)
        if d.get('delete'):
            if have:
                del rows[i]
        else:
            new = dict(rows[i]) if have else dict(latitude=0.0, longitude=0.0, location='Anywhere', nakFallOver=False, nakFallOverCount=50, packetDump=False, debug=False)
            new.update(name=_text(d.get('name'), 'Name', r'[A-Za-z0-9_-]{1,32}'), enable=bool(d.get('enable')), masterAddress=_text(d.get('masterAddress'), 'Address', HOST),
                       masterPort=_int(d.get('masterPort'), 1, 65535, 'Port'), peerId=_int(d.get('peerId'), 1, 999999999, 'ID'), encrypted=bool(d.get('encrypted')))
            if d.get('password'):
                new['password'] = _text(d['password'], 'Password')
            if d.get('presharedKey'):
                new['presharedKey'] = _text(d['presharedKey'], 'Link key', r'[0-9A-Fa-f]{64}').upper()
            if not new.get('password') or new['encrypted'] and not new.get('presharedKey'):
                raise UserError('It needs a password' + (' and a 64 character link key.' if new['encrypted'] else '.'))
            new.setdefault('presharedKey', '0' * 64)
            if have:
                rows[i] = new
            else:
                rows.append(new)
        txt = lambda v: ('true' if v else 'false') if isinstance(v, bool) else str(v) if isinstance(v, (int, float)) else '"%s"' % v
        body = []
        for r in rows:
            for n, k in enumerate(k for k in UP if k in r):
                body.append(('    - ' if n == 0 else '      ') + k + ': ' + txt(r[k]))
        L, a, b = self._up_block()
        self.write('fne-config.yml', '\n'.join(L[:a] + (['peers:'] + body if rows else ['peers: []']) + L[b:]))
        self._try_service('fne', 'restart')

    # ---- bridge and patch -----------------------------------------------------
    def _fne_login(self):
        """How a helper program on this machine reaches the FNE."""
        here = 'fne' in self.roles()
        t, pre = self.read_conf('fne' if here else 'host'), 'master.' if here else 'network.'
        g = lambda k: yamlform.get(t, pre + k)
        return dict(address='127.0.0.1' if here else g('address'), port=g('port'), password=str(g('password')), psk=str(g('presharedKey')),
                    kmf=str(yamlform.get(t, 'master.kmf.presharedKey')) if here else None)

    def audio_devices(self):
        if 'bridge' not in self.jobs.installed():
            return dict(input=[], output=[])
        r = subprocess.run([os.path.join(self.services.bindir, 'dvmbridge'), '-h'], capture_output=True, text=True, timeout=15)
        out = {}
        for k in ('Input', 'Output'):
            m = re.search(r'Audio %s Devices:\n((?:\s+\d+: .*\n?)*)' % k, r.stdout + r.stderr)
            out[k.lower()] = [l.split(': ', 1)[1].strip() for l in (m.group(1) if m else '').split('\n') if ': ' in l]
        return out

    def extra_get(self, w):
        t = self.read_conf(w)
        g = lambda k: yamlform.get(t, k) if t else None
        on = w in self.extras()
        out = dict(installed=w in self.jobs.installed(), on=on, service=self.services.status(w) if on else None)
        if w == 'patch':
            out.update({k: g('network.' + k) for k in ('sourceTGID', 'destinationTGID', 'twoWay')}, mode=MODES.get(g('system.digiMode'), 'p25'),
                       srcKey=g('network.srcTek.tekKeyId') if g('network.srcTek.enable') else '', dstKey=g('network.dstTek.tekKeyId') if g('network.dstTek.enable') else '',
                       reflector=bool(g('system.mmdvmP25Reflector')), gateway=bool(g('system.mmdvmDMRGateway')),
                       gwAddress=g('network.mmdvmGatewayAddress') or '127.0.0.1', gwPort=g('network.mmdvmGatewayPort') or 42020)
        else:
            try:
                env = dict(re.findall(r'^(IN|OUT)=(\d+)$', open(self.p('bridge.env')).read(), re.M))
            except OSError:
                env = {}
            out.update(tg=g('network.destinationId'), source=g('network.sourceId'), mode=MODES.get(g('system.txMode'), 'p25') if t else 'p25',
                       key=g('system.tek.tekKeyId') if g('system.tek.enable') else '', audio='card' if g('system.localAudio') else 'udp', usrp=bool(g('system.udpUsrp')),
                       sendAddress=g('system.udpSendAddress') or '127.0.0.1', sendPort=g('system.udpSendPort') or 34001, recvPort=g('system.udpReceivePort') or 32001,
                       rxGain=g('system.rxAudioGain') or 1.0, txGain=g('system.txAudioGain') or 1.0, devices=self.audio_devices(), inDev=int(env.get('IN', 0)), outDev=int(env.get('OUT', 0)))
        return out

    def extra_save(self, w, d):
        if w not in ('bridge', 'patch'):
            raise UserError('Unknown program.')
        if d.get('off'):
            if self.services.status(w)['running']:
                self._try_service(w, 'stop')
            self.settings['extras'] = [x for x in self.extras() if x != w]
            return self.save_settings()
        if w not in self.jobs.installed():
            raise UserError('Install it first, on the System page.')
        t = self.read_conf(w) or open(os.path.join(HERE, 'templates', w + '-config.example.yml')).read()
        n, pid = self._fne_login(), 100901 if w == 'bridge' else 100902
        ch = {'daemon': False, 'log.useSyslog': False, 'log.filePath': self.logs, 'log.fileRoot': w.upper(), 'log.displayLevel': 0, 'network.id': pid, 'network.address': n['address'],
              'network.port': n['port'], 'network.password': n['password'], 'network.encrypted': True, 'network.presharedKey': n['psk'], 'system.identity': w.upper()}
        if n['kmf']:
            ch['network.kmfPresharedKey'] = n['kmf']
        mode = {v: k for k, v in MODES.items()}.get(d.get('mode'))
        if not mode or w == 'patch' and mode > 2:
            raise UserError('Pick a mode.')
        top = 16777215 if mode == 1 else 65535
        if w == 'patch':
            a, b = _int(d.get('sourceTGID'), 1, top, 'From talkgroup'), _int(d.get('destinationTGID'), 1, top, 'To talkgroup')
            if a == b:
                raise UserError('Pick two different talkgroups.')
            if d.get('reflector') and mode != 2 or d.get('gateway') and mode != 1:
                raise UserError('The MMDVM reflector is for P25 and the MMDVM gateway is for DMR.')
            s, e = _kid(d.get('srcKey')), _kid(d.get('dstKey'))
            secure = bool(s or e)
            ch.update({'network.sourceTGID': a, 'network.destinationTGID': b, 'network.twoWay': bool(d.get('twoWay')), 'system.digiMode': mode,
                       'network.srcTek.enable': bool(s), 'network.srcTek.tekKeyId': _num(s), 'network.dstTek.enable': bool(e), 'network.dstTek.tekKeyId': _num(e),
                       'system.mmdvmP25Reflector': bool(d.get('reflector')), 'system.mmdvmDMRGateway': bool(d.get('gateway')),
                       'network.mmdvmGatewayAddress': _text(d.get('gwAddress') or '127.0.0.1', 'Gateway address', HOST), 'network.mmdvmGatewayPort': _int(d.get('gwPort') or 42020, 1, 65535, 'Gateway port')})
        else:
            k, udp = _kid(d.get('key')), d.get('audio') != 'card'
            secure = bool(k)
            ch.update({'network.destinationId': _int(d.get('tg'), 1, top, 'Talkgroup'), 'network.sourceId': _int(d.get('source'), 1, 16777215, 'Radio ID'), 'system.txMode': mode,
                       'system.tek.enable': secure, 'system.tek.tekKeyId': _num(k), 'system.localAudio': not udp, 'system.udpAudio': udp, 'system.udpUsrp': bool(d.get('usrp')),
                       'system.udpSendAddress': _text(d.get('sendAddress') or '127.0.0.1', 'Send address', HOST), 'system.udpSendPort': _int(d.get('sendPort') or 34001, 1, 65535, 'Send port'),
                       'system.udpReceivePort': _int(d.get('recvPort') or 32001, 1, 65535, 'Receive port'), 'system.rxAudioGain': float(d.get('rxGain') or 1), 'system.txAudioGain': float(d.get('txGain') or 1)})
        if secure and not n['kmf']:
            raise UserError('Encryption here needs the FNE on this same machine, because that is where the keys are.')
        if w == 'bridge':
            self.write('bridge.env', 'IN=%d\nOUT=%d\n' % (_int(d.get('inDev') or 0, 0, 99, 'Input'), _int(d.get('outDev') or 0, 0, 99, 'Output')), keep=False)
        self.write(w + '-config.yml', yamlform.set_many(t, ch))
        self.settings['extras'] = sorted(set(self.extras()) | {w})
        self.save_settings()
        if secure:
            head, rows = self._peer_rows()
            if not any(c[0] == str(pid) and c[4] == '1' for c in rows):
                self._save_peers(head, [c for c in rows if c[0] != str(pid)] + [[str(pid), '', '0', w, '1', '0', '0', '0', '4', '40000', '0', '1']])
        self._try_service(w, 'restart')

    # ---- direct commands ------------------------------------------------------
    def control_run(self, cid, vals, safe_only=False):
        try:
            side, method, paths, body = control.request(cid, vals or {})
        except ValueError as e:
            raise UserError(str(e))
        if side not in self.roles():
            raise UserError('That program does not run on this machine.')
        if safe_only and control.BY[cid][8]:
            raise UserError('This access token may not run that command.')
        m = re.match(r'/(p25|dmr|nxdn)/', paths[0])
        if m and side == 'host' and not yamlform.get(self.read_conf('host'), 'protocols.%s.enable' % m.group(1)):
            # dvmhost crashes on some of these when the mode is off
            raise UserError('%s is not enabled at this site.' % m.group(1).upper())
        self.connect()
        cli = self.fne if side == 'fne' else self.host
        out = cli.get(paths[0]) if method == 'GET' else cli.put(paths[0], body)
        for p in paths[1:]:
            cli.get(p)
        return dict(result={k: v for k, v in out.items() if k != 'status'})

    def unknown(self):
        with self.events.lock:
            return dict(rows=list(self.events.unknown)[::-1])

    # ---- calibration ----------------------------------------------------------
    def cal_start(self, freq=None):
        """freq in MHz calibrates there, both ways, whatever the channel is. Tuning
        errors grow with frequency, so cal_keep scales the result to the channel."""
        with self.lock:
            if self.cal and self.cal.running():
                return
            if 'host' not in self.roles():
                raise UserError('There is no board on this machine.')
            if self.services.status('host')['running']:
                self._try_service('host', 'stop')
            tmp = os.path.join(self.run, 'cal.yml')
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
                text = self.read_conf('host')
                self.cal_freq = None
                if freq not in (None, ''):
                    c = self.channel()
                    if c['board'] == 'v24':
                        raise UserError('A V.24 station is aligned with its own software.')
                    _, iden = self._channel(text, dict(mode='bench', tx=freq, nac=str(c['nac'])))
                    self.cal_freq = float(freq)
                    iden_file = os.path.join(self.run, 'cal_iden.dat')
                    with open(iden_file, 'w') as g:
                        g.write(iden)
                    text = yamlform.set_many(text, {'system.duplex': False, 'system.simplexSameFrequency': True, 'system.iden_table.file': iden_file})
                f.write(text)
            self.cal = cal.Cal(os.path.join(self.services.bindir, 'dvmhost'), tmp, self.conf, lambda: self._try_service('host', 'start'))

    def cal_poll(self):
        c = self.cal
        if not c:
            return dict(running=False, text='', tx=False, why='', auto=None)
        c.seen = time.time()
        return dict(running=c.running(), ready=c.ready, text=c.text[-8000:], tx=bool(c.tx_since), why=c.why, auto=c.auto, freq=self.cal_freq)

    def _cal_on(self):
        if not self.cal or not self.cal.running():
            raise UserError('Calibration is not running.')
        return self.cal

    def cal_sweep(self, stop=False):
        c = self._cal_on()
        c.cancel() if stop else c.sweep()

    def cal_tx(self, on, offset=None):
        if offset is not None:
            _int(offset, -20000, 20000, 'Transmit offset')
        c = self._cal_on(); c.cancel()
        try:
            c.transmit(bool(on), offset)
        except (ValueError, OSError) as e:
            raise UserError(str(e))

    def cal_keep(self, d):
        """Save what calibration found, scaled from the frequency it was done on."""
        c, ch = self.channel(), {}
        for k, key, on in (('rx', 'rxTuning', c['rx']), ('tx', 'txTuning', c['tx'])):
            if d.get(k) is not None:
                v = _int(d[k], -20000, 20000, 'Offset') * (float(on) / self.cal_freq if self.cal_freq else 1)
                ch['system.modem.hotspot.' + key] = int(round(v / 5) * 5)
        if not ch:
            raise UserError('There is nothing to save yet.')
        self.write('config.yml', yamlform.set_many(self.read_conf('host'), ch))
        return dict(saved={k.split('.')[-1]: v for k, v in ch.items()})

    def cal_send(self, keys):
        if not self.cal or not self.cal.running():
            raise UserError('Calibration is not running.')
        try:
            self.cal.send(keys)
        except (ValueError, OSError) as e:
            raise UserError(str(e))
        if keys in ('S', 's'):
            time.sleep(0.8)
            return dict(saved=self._cal_save())

    def _cal_save(self):
        """DVM saves by rewriting the file without its notes, so only the changed values are copied back."""
        new = {i['path']: i.get('value') for i in yamlform.parse(open(os.path.join(self.run, 'cal.yml')).read()) if i['kind'] != 'section'}
        t, ch = self.read_conf('host'), {}
        for i in yamlform.parse(t):
            p, v = i['path'], new.get(i['path'])
            if i['kind'] == 'section' or v is None or not p.startswith('system.modem.') or p.startswith('system.modem.protocol.'):
                continue
            v = {'bool': lambda: str(v).lower() in ('true', '1'), 'int': lambda: int(float(v)), 'float': lambda: float(v)}.get(i['kind'], lambda: v)()
            if v != i['value']:
                ch[p] = v
        if ch:
            self.write('config.yml', yamlform.set_many(t, ch))
        return ch

    def cal_stop(self):
        if self.cal:
            self.cal.stop()

    # ---- feeds and access tokens ------------------------------------------------
    def feeds_get(self):
        c = self.settings.get('feeds') or {}
        m = c.get('mqtt') or {}
        return dict(mqtt=dict({k: v for k, v in m.items() if k != 'password'}, has_password=bool(m.get('password'))), syslog=c.get('syslog') or {}, state=self.feeds.state,
                    tokens=[dict(id=k, name=v['name'], scope=v['scope'], added=v['added']) for k, v in (self.settings.get('tokens') or {}).items()])

    def feeds_save(self, d):
        m, s, old = d.get('mqtt') or {}, d.get('syslog') or {}, (self.settings.get('feeds') or {}).get('mqtt') or {}
        for x, n in ((m, 'MQTT'), (s, 'syslog')):
            if x.get('enable') and not x.get('host'):
                raise UserError('The %s server needs an address.' % n)
        addr = lambda v: _text(v, 'Address', r'[A-Za-z0-9.:-]{0,253}')
        self.settings['feeds'] = dict(
            mqtt=dict(enable=bool(m.get('enable')), host=addr(m.get('host')), port=_int(m.get('port') or 1883, 1, 65535, 'MQTT port'), tls=bool(m.get('tls')), user=_text(m.get('user'), 'User name'),
                      password=str(m.get('password') or '') or old.get('password', ''), prefix=_text(m.get('prefix') or 'dvm', 'Topic', r'[A-Za-z0-9_/-]{1,64}')),
            syslog=dict(enable=bool(s.get('enable')), host=addr(s.get('host')), port=_int(s.get('port') or 514, 1, 65535, 'Syslog port'), tcp=bool(s.get('tcp')), debug=bool(s.get('debug'))))
        self.save_settings()
        self.feeds.reset()

    def token_add(self, d):
        if d.get('scope') not in ('read', 'control'):
            raise UserError('Pick what it may do.')
        t = 'dvm_' + secrets.token_urlsafe(32)
        self.settings.setdefault('tokens', {})[secrets.token_hex(4)] = dict(name=_text(d.get('name') or 'Token', 'Name'), scope=d['scope'], added=int(time.time()),
                                                                          hash=hashlib.sha256(t.encode()).hexdigest())
        self.save_settings()
        return dict(token=t)

    def token_scope(self, t):
        h = hashlib.sha256(str(t).encode()).hexdigest()
        return next((v['scope'] for v in (self.settings.get('tokens') or {}).values() if secrets.compare_digest(v['hash'], h)), None)

    def token_delete(self, i):
        (self.settings.get('tokens') or {}).pop(i, None)
        self.save_settings()
