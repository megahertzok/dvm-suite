#!/usr/bin/env python3
"""DVM Manager: web interface for dvmhost, dvmfne and its KMF."""
import argparse, base64, datetime, hashlib, hmac, http.cookies, http.server, ipaddress, json, os, re, secrets, signal, socket, ssl, sys, threading, time, traceback, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dvmm import console, control            # noqa: E402
from dvmm.app import App, UserError          # noqa: E402
from dvmm.hub import Agent, Hub              # noqa: E402
from dvmm.passkeys import Refused            # noqa: E402
from dvmm.rest import RestError              # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'index.html')
SESSIONS, FAILS, LOCK = {}, {}, threading.Lock()
LIFE = 12 * 3600
FONTS = os.path.join(os.path.dirname(STATIC), 'fonts')
# Never at the public address, here or on a machine behind it: whatever asks for the
# password, and whatever shows or takes a key, a password or a join code.
LOCAL_ONLY = {'claim', 'login', 'hub/enable', 'link/join', 'link/trust', 'tokens/add', 'radios/new', 'radios/newkek', 'radios/sheet', 'keys/reveal', 'keys/export', 'keys/import', 'keys/add',
              'backup', 'restore', 'password', 'keys/bulk', 'files/get', 'files/save', 'files/version', 'network/join', 'network/remote', 'remote/save', 'remote/off', 'passkeys/link', 'hub/invite', 'peers/save', 'upstream/save'}


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + '$' + hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def check_pw(pw, stored):
    return hmac.compare_digest(hash_pw(pw, stored.split('$')[0]), stored)


CORE = None


class Handler(http.server.BaseHTTPRequestHandler):
    secure, public = True, False
    server_version, sys_version = 'DVMManager', ''
    protocol_version = 'HTTP/1.1'
    timeout = 60

    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype='application/json', extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                     ('X-Frame-Options', 'DENY'), ('Referrer-Policy', 'no-referrer'),
                     ('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def cookie(self):
        c = http.cookies.SimpleCookie()
        try:
            c.load(self.headers.get('Cookie') or '')
        except http.cookies.CookieError:
            return None
        return c['dvm'].value if 'dvm' in c else None

    def do_GET(self):
        path = self.path.split('?')[0]
        if self.public and not self.ours():
            return self.reply(404, {'error': 'Not found'})
        f = re.fullmatch(r'/fonts/(roboto-[345]00\.woff2)', path)
        if f:
            return self.reply(200, open(os.path.join(FONTS, f[1]), 'rb').read(), 'font/woff2')
        if path == '/' or re.fullmatch(r'/n/[0-9a-f]{12}/', path):
            return self.reply(200, open(STATIC, 'rb').read(), 'text/html; charset=utf-8')
        if path == '/ws/console':
            return self.websocket()
        if self.public:
            return self.reply(404, {'error': 'Not found'})
        m = re.fullmatch(r'/get/([A-Za-z0-9._-]{20,600})', path)
        script = m and CORE.hub.on() and CORE.hub.script(m.group(1))
        if script:
            return self.reply(200, script, 'text/plain; charset=utf-8')
        if path.startswith('/api/') and self.headers.get('Authorization'):
            return self.serve(path, {})      # reports are easy to read with a token
        self.reply(404, {'error': 'Not found'})

    def websocket(self):
        """The dispatch console's audio. Same sign-in as the rest, and only from our own page."""
        h = self.headers
        origin = urllib.parse.urlsplit(h.get('Origin') or '').hostname or ''
        if (h.get('Upgrade') or '').lower() != 'websocket' or not h.get('Sec-WebSocket-Key') or origin != (h.get('Host') or '').split(':')[0].lower():
            return self.reply(400, {'error': 'Bad request.'})
        sid = CORE.valid(self.cookie(), self.public)
        if not sid:
            return self.reply(401, {'error': 'Sign in first.'})
        self.send_response(101)
        for k, v in (('Upgrade', 'websocket'), ('Connection', 'Upgrade'), ('Sec-WebSocket-Accept', console.WebSocket.accept_key(h['Sec-WebSocket-Key']))):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True
        CORE.app.console.serve(console.WebSocket(self.connection, self.rfile), 'passkey' if self.public else 'browser')

    def ours(self):
        """The tunnel only carries the one address that was set up."""
        r = CORE.app.settings.get('remote') or {}
        return bool(r.get('on') and (self.headers.get('Host') or '').split(':')[0].lower() == r.get('host'))

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if n > 9_000_000 or n < 0:
            self.close_connection = True
            return self.reply(413, {'error': 'Too large.'})
        raw = self.rfile.read(n)
        # a custom header cannot be sent cross-site without permission
        if self.headers.get('X-DVM') != '1' and not self.headers.get('Authorization'):
            return self.reply(403, {'error': 'Bad request.'})
        try:
            d = json.loads(raw or b'{}')
            assert isinstance(d, dict)
        except (ValueError, AssertionError):
            return self.reply(400, {'error': 'That request was not JSON.'})
        self.serve(self.path, d)

    def serve(self, path, d):
        try:
            ip, hub = self.client_address[0], CORE.hub
            if self.public:
                return self.serve_public(path, d)
            if path.startswith('/hub/') and hub.on():
                out = dict(join=hub.join, poll=hub.poll, answer=hub.answer).get(path[5:], lambda d: None)(d)
                return self.reply(200, out) if out is not None else self.reply(403, {'error': 'DVM Center does not know this machine. Join it again with a new code.'})
            m = re.fullmatch(r'/n/([0-9a-f]{12})(/api/[a-z0-9/]+)', path)
            if m:
                sid = self.cookie()
                if not CORE.valid(sid):
                    return self.reply(401, {'error': 'Sign in to DVM Center first.', 'suite': True})
                code, out = hub.forward(m.group(1), m.group(2), d, sid)
                return self.reply(code, out)
            auth = self.headers.get('Authorization') or ''
            if auth:
                code, out, new = CORE.token(path, d, auth[7:] if auth.startswith('Bearer ') else '', ip)
            else:
                code, out, new = CORE.handle(path, d, self.cookie(), ip)
            self.reply(code, out, extra=[('Set-Cookie', 'dvm=%s; Path=/; HttpOnly; SameSite=Strict%s' % (new, '; Secure' if self.secure else ''))] if new else ())
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

    def serve_public(self, path, d):
        """Through the tunnel: passkeys only, and nothing in LOCAL_ONLY."""
        if not self.ours() or self.headers.get('Authorization') or self.headers.get('X-DVM') != '1':
            return self.reply(404, {'error': 'Not found'})
        host, pk, new = CORE.app.settings['remote']['host'], CORE.app.pk, None
        m = re.fullmatch(r'(?:/n/([0-9a-f]{12}))?/api/([a-z0-9/-]+)', path)
        if not m:
            return self.reply(404, {'error': 'Not found'})
        node, name, sid = m[1], m[2], self.cookie()
        try:
            if name.startswith('passkey/') and not node:
                if name == 'passkey/options':
                    tok = d.get('token')
                    if tok and not pk.link_ok(tok):
                        raise Refused('That link expired or was already used. Make a new one on your own network.')
                    out = dict(challenge=pk.challenge('new' if tok else 'login'), rp=host)
                elif name == 'passkey/register':
                    pk.register(d, host); out = {}
                elif name == 'passkey/login':
                    p = pk.sign_in(d, host); new = CORE.start_session('pk:' + p['id']); out = {}
                else:
                    return self.reply(404, {'error': 'Not found'})
                return self.reply(200, out, extra=[('Set-Cookie', 'dvm=%s; Path=/; HttpOnly; SameSite=Strict; Secure; Max-Age=%d' % (new, 30 * 86400))] if new else ())
        except Refused as e:
            return self.reply(400, {'error': str(e)})
        if name in LOCAL_ONLY:
            return self.reply(400, {'error': 'That shows or changes a key or a password, so it only works on your own network.', 'local': True})
        ok = CORE.valid(sid, True)
        if node:
            if not ok:
                return self.reply(401, {'error': 'Sign in first.', 'suite': True})
            code, out = CORE.hub.forward(node, '/api/' + name, d, sid)
        elif name == 'hello':
            code, out = 200, CORE.route('/api/hello', d, ok, 'public')[0]
        else:
            code, out, _ = CORE.handle('/api/' + name, d, sid, 'public')
        if name == 'hello' and code == 200:
            out = dict(out, public=True)
        if name == 'settings' and code == 200:      # passwords and link keys stay home
            out = dict(items=[dict(i, value='') if i.get('secret') else i for i in out['items']])
        self.reply(code, out)


class Public(Handler):
    """Loopback only. cloudflared connects here, and it alone faces the internet."""
    public = True


class Core:
    """Every request ends up here, from a browser, an access token or a DVM Center."""

    def __init__(self, app, setup_code):
        self.app, self.setup_code, self.hub, self.agent = app, setup_code, Hub(app), Agent(app, self.handle)

    def valid(self, sid, public=False):
        """A password session works here and a passkey session works at the public address, never the other way round."""
        with LOCK:
            until, how = SESSIONS.get(sid, (0, ''))
            if until <= time.time() or how.startswith('pk:') != public:
                return None
            if public and not any('pk:' + p['id'] == how for p in self.app.pk.all()):
                del SESSIONS[sid]          # its passkey was removed
                return None
            SESSIONS[sid] = (time.time() + (30 * 86400 if public else LIFE), how)
        return sid

    def start_session(self, how='pw'):
        sid = secrets.token_urlsafe(32)
        with LOCK:
            for k in [k for k, v in SESSIONS.items() if v[0] < time.time()]:
                del SESSIONS[k]
            SESSIONS[sid] = (time.time() + (30 * 86400 if how != 'pw' else LIFE), how)
        return sid

    def guard(self, pw, ip):
        """Password check, slowed after repeated misses from one address."""
        with LOCK:
            n, until = FAILS.get(ip, (0, 0))
        if until > time.time():
            raise UserError('Too many wrong passwords. Wait %d seconds.' % (until - time.time() + 1))
        ok = check_pw(str(pw or ''), self.app.settings.get('admin', hash_pw(secrets.token_hex(8))))
        with LOCK:
            if ok:
                FAILS.pop(ip, None)
            else:
                FAILS[ip] = (n + 1, time.time() + (min(300, 5 * 2 ** (n - 4)) if n >= 4 else 0))
        if not ok:
            raise UserError('Wrong password.')

    def handle(self, path, d, sid, ip):
        """(status, answer, new session or None)"""
        try:
            out, new = self.route(path, d, self.valid(sid, ip == 'public'), ip)
            return 200, out if out is not None else {}, new
        except (UserError, RestError, Refused) as e:
            return 400, {'error': str(e)}, None
        except PermissionError:
            return 401, {'error': 'Sign in first.'}, None
        except (ValueError, KeyError, TypeError):
            traceback.print_exc()
            return 400, {'error': 'That request was missing something.'}, None
        except Exception:
            traceback.print_exc()
            return 500, {'error': 'Something broke inside DVM Manager. Its service log has the details.'}, None

    # what an access token may reach. Keys, settings and files never.
    READ = {'overview', 'rekeys', 'log', 'radios', 'network', 'unknown', 'control', 'system', 'report'}
    CONTROL = READ | {'control/run', 'radios/command'}

    def token(self, path, d, tok, ip):
        name = path[5:] if path.startswith('/api/') else ''
        key = 'token ' + ip
        with LOCK:
            n, until = FAILS.get(key, (0, 0))
        scope = self.app.token_scope(tok) if until < time.time() else None
        if not scope:
            with LOCK:
                FAILS[key] = (n + 1, time.time() + (30 if n >= 9 else 0))
            return 401, {'error': 'That access token is not valid.'}, None
        if name not in (self.CONTROL if scope == 'control' else self.READ):
            return 403, {'error': 'This access token may not do that.'}, None
        if name == 'radios/command' and d.get('command') in ('inhibit', 'uninhibit'):
            return 403, {'error': 'This access token may not do that.'}, None
        if name == 'control/run':
            return self.handle_as(lambda: self.app.control_run(d.get('id'), d.get('values'), safe_only=True))
        return self.handle_as(lambda: self.route(path, d, 'token', ip)[0])

    def handle_as(self, fn):
        try:
            return 200, fn() or {}, None
        except (UserError, RestError) as e:
            return 400, {'error': str(e)}, None
        except (ValueError, KeyError, TypeError):
            return 400, {'error': 'That request was missing something.'}, None

    def route(self, path, d, sid, ip):
        a = self.app
        # who did something on the console, for its history: a browser on this network, a passkey from outside, or a token
        who = 'API' if sid == 'token' else 'passkey' if ip == 'public' else 'dispatcher'
        if path == '/api/hello':
            return dict(claimed='admin' in a.settings, signedin=bool(sid), role=a.settings.get('role'), name=a.settings.get('name', ''), suite=a.settings.get('suite', '') if sid else '',
                        hub=self.hub.on() if sid else False, needcode=ip != 'suite', trust=ip == 'suite' and bool(a.settings.get('trust_center')), local=ip != 'public'), None
        if path == '/api/claim':
            with LOCK:
                if 'admin' in a.settings:
                    raise UserError('This machine already has a password.')
                # joining with a one-time suite code already proved who is asking
                if ip != 'suite' and not hmac.compare_digest(str(d.get('code', '')).strip().upper(), self.setup_code):
                    time.sleep(1)
                    raise UserError('Wrong setup code. The installer printed it at the end.')
                if len(d.get('password', '')) < 10:
                    raise UserError('Use at least 10 characters.')
                a.settings['admin'] = hash_pw(d['password']); a.settings['trust_center'] = ip == 'suite' and bool(d.get('trust')); a.save_settings()
            a.signed_in(d['password'])
            return {}, self.start_session()
        if path == '/api/login':
            self.guard(d.get('password'), ip)
            a.signed_in(d['password'])
            return {}, self.start_session()
        if path == '/api/center-login' and ip == 'suite' and a.settings.get('trust_center') and 'admin' in a.settings:
            return {}, self.start_session()       # this machine agreed to take the Center's word for it
        if not sid:
            raise PermissionError
        b64 = lambda k: base64.b64decode(d[k])
        R = {
            'overview': a.overview, 'center': self.center, 'app/add': lambda: a.app_add(d), 'app/remove': lambda: a.app_remove(d['app']), 'remote': a.remote, 'passkeys/remove': lambda: a.pk.remove(str(d['id'])), 'rekeys': lambda: dict(rekeys=a.events.rekeys(), names={r['rid']: r['alias'] for r in a.radios_list()}, now=time.time()),
            'log': lambda: dict(rows=a.events.log(d.get('src'), int(d.get('after', 0)))),
            'setup': lambda: a.setup(d), 'channel': a.channel, 'channel/save': lambda: a.set_channel(d),
            'keys': lambda: dict(keys=a.keys_list()), 'keys/add': lambda: a.key_add(d),
            'keys/delete': lambda: a.key_delete(d['kind'], int(d['index']), d['kcv']), 'radios': lambda: dict(radios=a.radios_list(), keys=a.keys_list()),
            'radios/save': lambda: a.radio_save(d), 'radios/delete': lambda: a.radio_delete(int(d['rid'])), 'radios/retire': lambda: a.radio_retire(int(d['rid'])), 'radios/command': lambda: a.radio_command(d),
            'radios/bulk': lambda: a.radio_bulk(d), 'tg/bulk': lambda: a.tg_bulk(d), 'commands': lambda: dict(sent=list(a.events.commands), fne=a.command_results(), pending=a.retry_view()),
            'groups': a.groups.all, 'groups/save': lambda: a.groups.save(d), 'groups/delete': lambda: a.groups.delete(d['kind'], str(d['id'])),
            'groups/assign': lambda: a.groups.assign(d['kind'], d['items'], d.get('add') or [], d.get('remove') or []), 'sites': lambda: dict(sites=a.sites()),
            'network': a.network, 'network/kmf': lambda: a.set_kmf(d), 'network/join': lambda: dict(code=a.make_join(d.get('address'))),
            'network/remote': lambda: a.go_remote(d.get('code') or ''), 'tg/save': lambda: a.tg_save(d), 'tg/delete': lambda: a.tg_delete(d),
            'settings': lambda: dict(items=a.settings_form(d['which']), programs=a.programs()), 'settings/save': lambda: a.settings_save(d['which'], d['changes']),
            'files': lambda: dict(files=a.file_names()), 'files/get': lambda: a.file_get(d['name']), 'files/save': lambda: a.file_save(d['name'], d['text']),
            'files/version': lambda: dict(text=a.file_version(d['name'], d['version'])), 'service': lambda: a._try_service(d['which'], d['action']),
            'board': a.board_identify, 'suite': lambda: a.set_suite(d.get('url')),
            'host/debug': lambda: a.host_debug(bool(d.get('on'))),
            'help': a.guides, 'report': a.report, 'system': a.system_info, 'install': lambda: a.install(d), 'job': lambda: a.jobs.status(d['job']), 'job/start': lambda: a.job(d['job'] if d['job'] in ('uart', 'reboot', 'check', 'manager') else 'none'),
            'updates': a.updates, 'strip': a.status_strip, 'firmware': lambda: a.firmware_job(d),
            'control': a.controls_catalog, 'control/run': lambda: a.control_run(d.get('id'), d.get('values')), 'unknown': a.unknown,
            'peers': a.peers_get, 'peers/save': lambda: a.peer_save(d), 'peers/delete': lambda: a.peer_delete(int(d['peerId'])), 'peers/only': lambda: a.peer_only(bool(d.get('on'))), 'upstream/save': lambda: a.upstream_save(d),
            'audio': lambda: dict(instances=[i for i in a.instances.list() if i['kind'] != 'console'], devices=a.audio_devices(), installed=a.jobs.installed(), fne='fne' in a.roles()),
            'audio/save': lambda: a.instances.save(d) if d.get('kind') in ('bridge', 'patch') else None, 'audio/delete': lambda: a.instances.delete(str(d['id'])),
            'audio/service': lambda: a.instances.act(str(d['id']), d['action']),
            'console': a.console.view, 'console/save': lambda: a.console.save(d), 'console/channel': lambda: a.console.channel_save(d), 'console/channel/delete': lambda: a.console.channel_delete(str(d['id'])),
            'console/page': lambda: a.console.page_save(d), 'console/page/delete': lambda: a.console.page_delete(d['id']), 'console/patch': lambda: a.console.patch(d), 'console/unpatch': lambda: a.console.unpatch(d['id']),
            'console/clear': lambda: a.console.clear_alarm(d['id'], d.get('who') or who), 'console/ack': lambda: a.console.ack_alarm(d['id'], d.get('who') or who),
            'console/monitor': lambda: a.console.monitor(d.get('rid'), d.get('seconds', 10)),
            'cal/start': lambda: a.cal_start(d.get('freq')), 'cal/sweep': lambda: a.cal_sweep(bool(d.get('stop'))), 'cal/tx': lambda: a.cal_tx(d.get('on'), d.get('offset')), 'cal/keep': lambda: a.cal_keep(d), 'cal/poll': a.cal_poll, 'cal/send': lambda: a.cal_send(str(d.get('keys', ''))), 'cal/stop': a.cal_stop,
            'feeds': a.feeds_get, 'feeds/save': lambda: a.feeds_save(d), 'tokens/delete': lambda: a.token_delete(d['id']),
            'hub': self.hub.list, 'hub/invite': lambda: self.invite(d), 'hub/remove': lambda: self.hub.remove(d['id']),
            'link': lambda: dict(linked=bool(a.settings.get('suite_link')), url=(a.settings.get('suite_link') or {}).get('url', ''), trust=bool(a.settings.get('trust_center')), state=self.agent.state, error=self.agent.error), 'link/leave': self.agent.unlink,
        }
        # these hand out or replace key material, so the password is asked again
        S = {
            'remote/save': lambda: a.remote_save(d), 'remote/off': a.remote_off, 'passkeys/link': a.passkey_link, 'link/trust': lambda: self.trust(bool(d.get('on'))),
            'hub/enable': lambda: self.hub_enable(bool(d.get('on'))), 'link/join': lambda: self.join(d.get('code') or ''), 'tokens/add': lambda: a.token_add(d),
            'radios/new': lambda: a.radio_new(d), 'radios/newkek': lambda: a.radio_newkek(int(d['rid'])), 'radios/sheet': lambda: a.load_sheet(int(d['rid'])),
            'keys/reveal': lambda: dict(key=a.key_get(d['kind'], d['index'])), 'keys/export': lambda: dict(file=base64.b64encode(a.key_export(d.get('filePassword'))).decode()),
            'keys/import': lambda: dict(count=a.key_import(b64('file'), d.get('filePassword') or '')), 'keys/bulk': lambda: a.key_bulk(d), 'backup': lambda: dict(file=base64.b64encode(a.backup()).decode()),
            'restore': lambda: a.restore(b64('file'), [p for p in ('host', 'fne') if p in d['parts']], d.get('filePassword') or ''), 'password': lambda: self.change_pw(d, sid),
        }
        name = path[5:] if path.startswith('/api/') else ''
        if name == 'logout':
            with LOCK:
                SESSIONS.pop(sid, None)
            return {}, None
        if name in S:
            self.guard(d.get('password'), ip)
            return S[name](), None
        if name in R:
            return R[name](), None
        raise UserError('Unknown request.')

    def center(self):
        return dict(self.hub.list(), me=self.app.brief())

    def trust(self, on):
        self.app.settings['trust_center'] = on; self.app.save_settings()

    def hub_enable(self, on):
        if on and not self.hub.pem:
            raise UserError('DVM Center needs the encrypted page. This one runs without it.')
        self.app.settings['hub'] = on; self.app.save_settings()

    def invite(self, d):
        if not self.hub.on():
            raise UserError('Turn on DVM Center first.')
        try:
            return self.hub.invite(str(d.get('address') or '').strip(), self.port)
        except ValueError as e:
            raise UserError(str(e))

    def join(self, code):
        try:
            self.agent.link(code.strip())
        except ValueError as e:
            raise UserError(str(e))

    def change_pw(self, d, sid):
        if len(d.get('new', '')) < 10:
            raise UserError('Use at least 10 characters.')
        self.app.settings['admin'] = hash_pw(d['new']); self.app.save_settings(); self.app.seal(d['new'])
        with LOCK:
            for k in [k for k, v in SESSIONS.items() if k != sid and v[1] == 'pw']:
                del SESSIONS[k]


def make_cert(path):
    """Self-signed certificate so passwords and keys are not sent in the clear."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key, host = ec.generate_private_key(ec.SECP256R1()), socket.gethostname()[:60] or 'dvm'
    name, now = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)]), datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host), x509.DNSName(host + '.local'), x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False)
            .sign(key, hashes.SHA256()))
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        f.write(cert.public_bytes(serialization.Encoding.PEM))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    ctx = None

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (OSError, ssl.SSLError)):      # a browser hanging up is not news
            super().handle_error(request, client_address)

    def finish_request(self, request, client_address):
        # TLS handshake happens in the worker thread, so one slow client cannot block the rest
        if self.ctx:
            request.settimeout(15)
            try:
                request = self.ctx.wrap_socket(request, server_side=True)
            except (ssl.SSLError, OSError):
                return
        self.RequestHandlerClass(request, client_address, self)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--conf', default='/etc/dvm'); p.add_argument('--logs', default='/var/log/dvm'); p.add_argument('--bin', default='/opt/dvm/bin')
    p.add_argument('--run', default='/run/dvm', help='RAM-backed folder for the unlocked FNE config')
    p.add_argument('--listen', default='0.0.0.0'); p.add_argument('--port', type=int, default=8443)
    p.add_argument('--public-port', type=int, default=0, help='loopback port the tunnel connects to (default: port + 2)')
    p.add_argument('--http', action='store_true', help='no TLS; only for use behind a tunnel or proxy on this machine')
    p.add_argument('--services', choices=('systemd', 'process'), default='systemd')
    o = p.parse_args()
    if o.http and o.listen not in ('127.0.0.1', '::1', 'localhost'):
        p.error('--http only works with --listen 127.0.0.1')
    os.umask(0o077)
    global CORE
    app = App(o.conf, o.logs, o.bin, o.services, o.run)
    Handler.secure = not o.http
    code, setup = app.p('setup-code'), ''
    if 'admin' not in app.settings:
        if not os.path.exists(code):
            app.write('setup-code', secrets.token_hex(4).upper(), keep=False)
        setup = open(code).read().strip()
        print('Setup code: ' + setup, flush=True)
    CORE = Core(app, setup)
    CORE.port = o.port
    try:
        app.boot()
    except UserError as e:
        print(e, flush=True)
    srv = Server((o.listen, o.port), Handler)
    if not o.http:
        cert = app.p('web.pem')
        if not os.path.exists(cert):
            make_cert(cert)
        srv.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); srv.ctx.load_cert_chain(cert)
        CORE.hub.pem = cert
    CORE.agent.start()
    app.public_port = o.public_port or o.port + 2
    try:
        pub = Server(('127.0.0.1', app.public_port), Public)
        threading.Thread(target=pub.serve_forever, daemon=True).start()
    except OSError as e:
        print('Remote access is off: port %d is taken (%s)' % (app.public_port, e), flush=True)

    def bye(*_):
        if app.cal:
            app.cal.stop()
        app.instances.stop_all(); app.services.stop_all(); os._exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGINT, bye)
    print('DVM Manager on port %d' % o.port, flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
