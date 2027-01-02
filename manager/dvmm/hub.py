"""One DVM Manager looking after others, the way a vCenter looks after hosts. The one in charge is the DVM Center.

Machines dial out to the suite and wait for work, so they can sit behind a home
router. A machine checks the suite's certificate against the fingerprint in its
join code before it says anything. The suite passes page requests through; each
machine still checks its own sign-in password, so the suite never stores one.
"""
import base64, hashlib, http.client, io, json, os, re, secrets, ssl, tarfile, threading, time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLD = 20


def _h(t):
    return hashlib.sha256(t.encode()).hexdigest()


class Hub:
    def __init__(self, app, pem=None):
        self.app, self.pem = app, pem
        self.lock = threading.Condition()
        self.invites, self.queue, self.wait, self.seen, self.info, self.sids = {}, {}, {}, {}, {}, {}
        self.nodes = {}
        if os.path.exists(app.p('nodes.json')):
            self.nodes = json.load(open(app.p('nodes.json')))

    def on(self):
        return bool(self.app.settings.get('hub'))

    def _save(self):
        self.app.write('nodes.json', json.dumps(self.nodes, indent=1), keep=False)

    def prints(self):
        """(certificate fingerprint, public key pin for curl)"""
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization as s
        c = x509.load_pem_x509_certificate(open(self.pem, 'rb').read())
        spki = c.public_key().public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)
        return hashlib.sha256(c.public_bytes(s.Encoding.DER)).hexdigest(), base64.b64encode(hashlib.sha256(spki).digest()).decode()

    # ---- the suite side ----------------------------------------------------
    def invite(self, address, port):
        if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', address or ''):
            raise ValueError('That is not an address.')
        t = secrets.token_hex(16)
        fp, pin = self.prints()
        with self.lock:
            self.invites = {k: v for k, v in self.invites.items() if v > time.time()}
            self.invites[t] = time.time() + 3600
        url = 'https://%s:%d' % (address, port)
        code = 'SUITE1.' + base64.urlsafe_b64encode(json.dumps(dict(u=url, f=fp, t=t)).encode()).decode().rstrip('=')
        return dict(code=code, command="curl -fsSk --pinnedpubkey 'sha256//%s' %s/get/%s | sudo bash" % (pin, url, code))

    def script(self, code):
        """A self-contained installer for a new machine, or None."""
        try:
            ok = self.invites.get(parse(code)['t'], 0) > time.time()
        except ValueError:
            ok = False
        if not ok:
            return None
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as t:
            for f in ('dvm_manager.py', 'dvmm', 'static', 'templates', 'guides', 'fixes', 'firmware', 'hat_flash.py', 'cli.py', 'changes.json', 'programs.json', 'dvm-job', 'install.sh'):
                t.add(os.path.join(HERE, f), f, filter=lambda i: None if '__pycache__' in i.name else i)
        # one function, so a download cut short does nothing
        return ('#!/usr/bin/env bash\nset -euo pipefail\ngo() {\nD=$(mktemp -d)\nbase64 -d > "$D/m.tgz" <<\'DVM_END\'\n%s\nDVM_END\n'
                'tar -xzf "$D/m.tgz" -C "$D"\nDVM_SRC="$D" bash "$D/install.sh" --join %s </dev/null\nrm -rf "$D"\n}\ngo\n' % (
                    base64.encodebytes(buf.getvalue()).decode().strip(), code)).encode()

    def join(self, d):
        with self.lock:
            if not self.on() or self.invites.pop(str(d.get('t')), 0) < time.time():
                return None
            nid, tok = secrets.token_hex(6), secrets.token_urlsafe(32)
            self.nodes[nid] = dict(name=str(d.get('name') or 'New machine')[:40], token=_h(tok), added=int(time.time()))
            self._save()
        return dict(id=nid, token=tok)

    def _auth(self, d):
        n = self.nodes.get(str(d.get('id')))
        return bool(n and secrets.compare_digest(n['token'], _h(str(d.get('token')))))

    def poll(self, d):
        if not self._auth(d):
            return None
        nid, end = d['id'], time.time() + HOLD
        with self.lock:
            self.seen[nid], self.info[nid] = time.time(), d.get('info') or {}
            while not self.queue.get(nid) and time.time() < end:
                self.lock.wait(end - time.time())
            self.seen[nid] = time.time()
            return dict(reqs=self.queue.pop(nid, []))

    def answer(self, d):
        if not self._auth(d):
            return None
        with self.lock:
            w = self.wait.get(d.get('n'))
            if w and w['node'] == d['id']:
                w['got'] = d
                self.lock.notify_all()
        return {}

    def online(self, nid):
        return time.time() - self.seen.get(nid, 0) < HOLD + 15

    def list(self):
        out = []
        for nid, n in self.nodes.items():
            i = self.info.get(nid, {})
            out.append(dict(id=nid, name=i.get('name') or n['name'], online=self.online(nid), seen=self.seen.get(nid), info=i))
        return dict(on=self.on(), nodes=sorted(out, key=lambda x: x['name'].lower()))

    def remove(self, nid):
        with self.lock:
            self.nodes.pop(nid, None)
            self._save()

    def forward(self, nid, path, d, sid):
        """(status, answer) from one machine."""
        if nid not in self.nodes:
            return 404, {'error': 'No such machine.'}
        if not self.online(nid):
            return 400, {'error': self.nodes[nid]['name'] + ' is not connected to DVM Center right now.'}
        n = secrets.token_hex(8)
        with self.lock:
            self.queue.setdefault(nid, []).append(dict(n=n, path=path, d=d, sid=self.sids.get((sid, nid))))
            w = self.wait[n] = dict(node=nid, got=None)
            self.lock.notify_all()
            end = time.time() + 60
            while not w['got'] and time.time() < end:
                self.lock.wait(end - time.time())
            del self.wait[n]
            g = w['got']
            if not g:
                return 400, {'error': 'That machine did not answer.'}
            if g.get('sid'):
                self.sids[(sid, nid)] = g['sid']
        return int(g['code']), g['out']


def parse(code):
    try:
        assert code.startswith('SUITE1.')
        b = code[7:].strip()
        j = json.loads(base64.urlsafe_b64decode(b + '=' * (-len(b) % 4)))
        assert re.fullmatch(r'https://[A-Za-z0-9.-]{1,253}:\d{1,5}', j['u']) and re.fullmatch(r'[0-9a-f]{64}', j['f']) and re.fullmatch(r'[0-9a-f]{32}', j['t'])
        return j
    except Exception:
        raise ValueError('That center code is not valid. Copy the whole thing.')


class Denied(Exception):
    pass


def post(url, pin, path, body, timeout=HOLD + 15):
    """POST to the suite, but only if it holds the certificate we expect."""
    u = urlsplit(url)
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    c = http.client.HTTPSConnection(u.hostname, u.port, timeout=timeout, context=ctx)
    try:
        c.connect()
        if hashlib.sha256(c.sock.getpeercert(True)).hexdigest() != pin:
            raise Denied('The machine at that address is not your DVM Center. Its certificate does not match.')
        c.request('POST', path, json.dumps(body).encode(), {'X-DVM': '1', 'Content-Type': 'application/json'})
        r = c.getresponse()
        data = json.loads(r.read() or b'{}')
        if r.status != 200:
            raise Denied(data.get('error', 'DVM Center said no.'))
        return data
    finally:
        c.close()


class Agent(threading.Thread):
    """On a joined machine: keeps a line open to the suite and runs what it asks."""

    def __init__(self, app, run):
        super().__init__(daemon=True)
        self.app, self.handle, self.state, self.error = app, run, 'off', ''

    def link(self, code):
        j = parse(code)
        import socket
        try:
            r = post(j['u'], j['f'], '/hub/join', dict(t=j['t'], name=self.app.settings.get('name') or socket.gethostname()), 15)
        except OSError as e:
            raise ValueError('Could not reach DVM Center at %s (%s).' % (j['u'], e))
        except Denied as e:
            raise ValueError(str(e))
        self.app.settings['suite_link'] = dict(url=j['u'], pin=j['f'], id=r['id'], token=r['token'])
        self.app.save_settings()

    def unlink(self):
        self.app.settings.pop('suite_link', None)
        self.app.save_settings()
        self.state = 'off'

    def _one(self, l, q):
        code, out, sid = self.handle(q['path'], q.get('d') or {}, q.get('sid'), 'suite')
        for _ in range(3):
            try:
                return post(l['url'], l['pin'], '/hub/answer', dict(id=l['id'], token=l['token'], n=q['n'], code=code, out=out, sid=sid), 30)
            except (OSError, Denied, ValueError):
                time.sleep(1)

    def run(self):
        f = self.app.p('suite-code')
        while True:
            l = self.app.settings.get('suite_link')
            if not l:
                if os.path.exists(f):
                    try:
                        self.link(open(f).read().strip()); os.remove(f)
                    except ValueError as e:
                        self.state, self.error = 'down', str(e)
                        print(e, flush=True)
                        time.sleep(10)
                else:
                    time.sleep(1)
                continue
            try:
                for q in post(l['url'], l['pin'], '/hub/poll', dict(id=l['id'], token=l['token'], info=self.app.brief()))['reqs']:
                    threading.Thread(target=self._one, args=(l, q), daemon=True).start()
                self.state, self.error = 'up', ''
            except Denied as e:
                self.state, self.error = 'down', str(e); time.sleep(20)
            except (OSError, ValueError, http.client.HTTPException) as e:
                self.state, self.error = 'down', 'Cannot reach DVM Center (%s).' % e; time.sleep(5)
