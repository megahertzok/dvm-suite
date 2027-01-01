"""Small client for the dvmfne and dvmhost REST APIs."""
import hashlib, json, ssl, threading, urllib.error, urllib.request


class RestError(Exception):
    pass


class DvmRest:
    def __init__(self, name):
        self.name, self.base, self.password, self.token = name, None, '', None
        self.lock = threading.Lock()

    def configure(self, address, port, password, tls=False):
        base = '%s://%s:%s' % ('https' if tls else 'http', '127.0.0.1' if address == '0.0.0.0' else address, port)
        if (base, password) != (self.base, self.password):
            self.base, self.password, self.token = base, password, None

    def _send(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header('Content-Type', 'application/json')
        if self.token:
            req.add_header('X-DVM-Auth-Token', self.token)
        ctx = None
        if self.base.startswith('https'):
            ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=4, context=ctx) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b'{}')
            except ValueError:
                return e.code, {}
        except (OSError, ValueError) as e:
            raise RestError('%s is not answering on its control port (%s).' % (self.name, getattr(e, 'reason', e)))

    def _login(self):
        self.token = None
        _, r = self._send('PUT', '/auth', {'auth': hashlib.sha256(self.password.encode()).hexdigest()})
        if not r.get('token'):
            raise RestError('%s refused the control password.' % self.name)
        self.token = r['token']

    def call(self, method, path, body=None):
        with self.lock:
            if not self.base:
                raise RestError(self.name + ' is not set up yet.')
            if not self.token:
                self._login()
            code, r = self._send(method, path, body)
            # DVM forgets its tokens on restart and answers 400 or 401
            if code == 401 or 'token' in str(r.get('message', '')).lower():
                self._login()
                code, r = self._send(method, path, body)
            if code >= 400 or r.get('status', 200) >= 400:
                raise RestError('%s said: %s' % (self.name, r.get('message') or 'error %s' % code))
            return r

    def get(self, path):
        return self.call('GET', path)

    def put(self, path, body):
        return self.call('PUT', path, body)
