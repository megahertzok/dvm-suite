#!/usr/bin/env python3
"""DVM Manager: web interface for dvmhost, dvmfne and its KMF."""
import argparse, base64, datetime, hashlib, hmac, http.cookies, http.server, ipaddress, json, os, secrets, signal, socket, ssl, sys, threading, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dvmm.app import App, UserError          # noqa: E402
from dvmm.rest import RestError              # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'index.html')
SESSIONS, FAILS, LOCK = {}, {}, threading.Lock()
LIFE = 12 * 3600


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + '$' + hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def check_pw(pw, stored):
    return hmac.compare_digest(hash_pw(pw, stored.split('$')[0]), stored)


class Handler(http.server.BaseHTTPRequestHandler):
    app, secure, setup_code = None, True, ''
    server_version, sys_version = 'DVMManager', ''
    protocol_version = 'HTTP/1.1'
    timeout = 30

    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype='application/json', extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                     ('X-Frame-Options', 'DENY'), ('Referrer-Policy', 'no-referrer'),
                     ('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def session(self):
        c = http.cookies.SimpleCookie()
        try:
            c.load(self.headers.get('Cookie') or '')
        except http.cookies.CookieError:
            return None
        sid = c['dvm'].value if 'dvm' in c else None
        with LOCK:
            if sid in SESSIONS and SESSIONS[sid] > time.time():
                SESSIONS[sid] = time.time() + LIFE
                return sid
        return None

    def start_session(self):
        sid = secrets.token_urlsafe(32)
        with LOCK:
            for k in [k for k, v in SESSIONS.items() if v < time.time()]:
                del SESSIONS[k]
            SESSIONS[sid] = time.time() + LIFE
        return ('Set-Cookie', 'dvm=%s; Path=/; HttpOnly; SameSite=Strict%s' % (sid, '; Secure' if self.secure else ''))

    def guard(self, pw):
        """Password check, slowed after repeated misses from one address."""
        ip = self.client_address[0]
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

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/':
            return self.reply(200, open(STATIC, 'rb').read(), 'text/html; charset=utf-8')
        self.reply(404, {'error': 'Not found'})

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if n > 6_000_000 or n < 0:
                self.close_connection = True
                return self.reply(413, {'error': 'Too large.'})
            raw = self.rfile.read(n)
            # a custom header cannot be sent cross-site without permission
            if self.headers.get('X-DVM') != '1':
                return self.reply(403, {'error': 'Bad request.'})
            d = json.loads(raw or b'{}')
            if not isinstance(d, dict):
                raise ValueError
            out = self.route(self.path, d)
            extra = ()
            if isinstance(out, tuple):
                out, extra = out
            self.reply(200, out if out is not None else {}, extra=extra)
        except (UserError, RestError) as e:
            self.reply(400, {'error': str(e)})
        except PermissionError:
            self.reply(401, {'error': 'Sign in first.'})
        except (ValueError, KeyError, TypeError):
            traceback.print_exc()
            self.reply(400, {'error': 'That request was missing something.'})
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass
        except Exception:
            traceback.print_exc()
            self.reply(500, {'error': 'Something broke inside DVM Manager. Its service log has the details.'})

    def route(self, path, d):
        a = self.app
        if path == '/api/hello':
            return dict(claimed='admin' in a.settings, signedin=bool(self.session()), role=a.settings.get('role'), name=a.settings.get('name', ''), suite=a.settings.get('suite', '') if self.session() else '')
        if path == '/api/claim':
            with LOCK:
                if 'admin' in a.settings:
                    raise UserError('This machine already has a password.')
                if not hmac.compare_digest(str(d.get('code', '')).strip().upper(), self.setup_code):
                    time.sleep(1)
                    raise UserError('Wrong setup code. The installer printed it at the end.')
                if len(d.get('password', '')) < 10:
                    raise UserError('Use at least 10 characters.')
                a.settings['admin'] = hash_pw(d['password']); a.save_settings()
            a.signed_in(d['password'])
            return {}, [self.start_session()]
        if path == '/api/login':
            self.guard(d.get('password'))
            a.signed_in(d['password'])
            return {}, [self.start_session()]
        sid = self.session()
        if not sid:
            raise PermissionError
        b64 = lambda k: base64.b64decode(d[k])
        R = {
            'overview': a.overview, 'rekeys': lambda: dict(rekeys=a.events.rekeys(), names={r['rid']: r['alias'] for r in a.radios_list()}, now=time.time()),
            'log': lambda: dict(rows=a.events.log(d.get('src'), int(d.get('after', 0)))),
            'setup': lambda: a.setup(d), 'channel': a.channel, 'channel/save': lambda: a.set_channel(d),
            'keys': lambda: dict(keys=a.keys_list()), 'keys/add': lambda: a.key_add(d),
            'keys/delete': lambda: a.key_delete(d['kind'], int(d['index']), d['kcv']), 'radios': lambda: dict(radios=a.radios_list(), keys=a.keys_list()),
            'radios/save': lambda: a.radio_save(d), 'radios/delete': lambda: a.radio_delete(int(d['rid'])), 'radios/retire': lambda: a.radio_retire(int(d['rid'])), 'radios/command': lambda: a.radio_cmd(d),
            'network': a.network, 'network/kmf': lambda: a.set_kmf(d), 'network/join': lambda: dict(code=a.make_join(d.get('address'))),
            'network/remote': lambda: a.go_remote(d.get('code') or ''), 'tg/save': lambda: a.tg_save(d), 'tg/delete': lambda: a.tg_delete(d),
            'settings': lambda: dict(items=a.settings_form(d['which'])), 'settings/save': lambda: a.settings_save(d['which'], d['changes']),
            'files': lambda: dict(files=a.file_names()), 'files/get': lambda: a.file_get(d['name']), 'files/save': lambda: a.file_save(d['name'], d['text']),
            'files/version': lambda: dict(text=a.file_version(d['name'], d['version'])), 'service': lambda: a._try_service(d['which'], d['action']),
            'board': a.board_identify, 'suite': lambda: a.set_suite(d.get('url')),
            'host/debug': lambda: a.host_debug(bool(d.get('on'))),
        }
        # these hand out or replace key material, so the password is asked again
        S = {
            'radios/new': lambda: a.radio_new(d), 'radios/newkek': lambda: a.radio_newkek(int(d['rid'])), 'radios/sheet': lambda: a.load_sheet(int(d['rid'])),
            'keys/reveal': lambda: dict(key=a.key_get(d['kind'], d['index'])), 'keys/export': lambda: dict(file=base64.b64encode(a.key_export(d.get('filePassword'))).decode()),
            'keys/import': lambda: dict(count=a.key_import(b64('file'), d.get('filePassword') or '')), 'backup': lambda: dict(file=base64.b64encode(a.backup()).decode()),
            'restore': lambda: a.restore(b64('file'), [p for p in ('host', 'fne') if p in d['parts']], d.get('filePassword') or ''), 'password': lambda: self.change_pw(d, sid),
        }
        name = path[5:] if path.startswith('/api/') else ''
        if name == 'logout':
            with LOCK:
                SESSIONS.pop(sid, None)
            return {}
        if name in S:
            self.guard(d.get('password'))
            return S[name]()
        if name in R:
            return R[name]()
        raise UserError('Unknown request.')

    def change_pw(self, d, sid):
        if len(d.get('new', '')) < 10:
            raise UserError('Use at least 10 characters.')
        self.app.settings['admin'] = hash_pw(d['new']); self.app.save_settings(); self.app.seal(d['new'])
        with LOCK:
            for k in [k for k in SESSIONS if k != sid]:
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
    p.add_argument('--http', action='store_true', help='no TLS; only for use behind a tunnel or proxy on this machine')
    p.add_argument('--services', choices=('systemd', 'process'), default='systemd')
    o = p.parse_args()
    if o.http and o.listen not in ('127.0.0.1', '::1', 'localhost'):
        p.error('--http only works with --listen 127.0.0.1')
    os.umask(0o077)
    Handler.app = app = App(o.conf, o.logs, o.bin, o.services, o.run)
    Handler.secure = not o.http
    code = app.p('setup-code')
    if 'admin' not in app.settings:
        if not os.path.exists(code):
            app.write('setup-code', secrets.token_hex(4).upper(), keep=False)
        Handler.setup_code = open(code).read().strip()
        print('Setup code: ' + Handler.setup_code, flush=True)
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

    def bye(*_):
        app.services.stop_all(); os._exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGINT, bye)
    print('DVM Manager on port %d' % o.port, flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
