"""Installs DVM programs and prepares the machine, through the root jobs in dvm-job."""
import json, os, re, shutil, subprocess, threading, time

JOBS = ('install', 'uart', 'reboot', 'firmware', 'check', 'manager', 'tunnel-on', 'tunnel-off')
PROGRAMS = {'fne': 'dvmfne', 'host': 'dvmhost', 'bridge': 'dvmbridge', 'patch': 'dvmpatch'}
LOGS = '/var/log/dvm-job'
COMMIT = 'a5ccc5131cc544fb6c427e288cadc7b0f2c72c4c'      # keep the same as dvm-job
FIXES = 10
BUILD = COMMIT + '-%d' % FIXES      # the release plus our fixes/. FIXES is the same number as in dvm-job
RELEASE = '2026-11-28'


class Jobs:
    def __init__(self, mode, bindir, confdir):
        self.mode, self.bindir, self.confdir = mode, bindir, confdir
        self.fake = {}      # process mode: job -> log lines

    def installed(self):
        return [w for w, b in PROGRAMS.items() if os.access(os.path.join(self.bindir, b), os.X_OK)]

    def start(self, job, want=(), restart=False, build=False):
        if job not in JOBS:
            raise ValueError('Unknown job.')
        if job == 'install':
            with open(os.path.join(self.confdir, 'wanted'), 'w') as f:
                f.write(''.join(PROGRAMS[w] + '\n' for w in want) + ('+restart\n' if restart else '') + ('+build\n' if build else ''))
        if job == 'firmware':
            with open(os.path.join(self.confdir, 'wanted-firmware'), 'w') as f:
                f.write(' '.join(want) + '\n')
        if self.mode == 'process':
            threading.Thread(target=self._pretend, args=(job, want), daemon=True).start()
            return
        r = subprocess.run(['sudo', '-n', '/usr/bin/systemctl', 'start', '--no-block', 'dvm-job@%s.service' % job], capture_output=True, text=True, timeout=30)
        if r.returncode:
            raise RuntimeError((r.stderr or 'could not start it').strip().split('\n')[-1])

    def _pretend(self, job, want):
        """Bench tests copy ready-made programs instead of building them."""
        log = self.fake[job] = ['==> ' + job]
        src = os.environ.get('DVM_TEST_BIN')
        os.makedirs(self.bindir, exist_ok=True)
        for w in want if job == 'install' else ():
            if not src:
                log.append('JOB FAILED (1)'); return
            shutil.copy2(os.path.join(src, PROGRAMS[w]), self.bindir); log.append('Installed ' + PROGRAMS[w])
        log.append('JOB OK')

    def status(self, job):
        if job not in JOBS:
            raise ValueError('Unknown job.')
        if self.mode == 'process':
            lines = self.fake.get(job, [])
            running = bool(lines) and not lines[-1].startswith('JOB ')
        else:
            r = subprocess.run(['systemctl', 'show', 'dvm-job@%s.service' % job, '-p', 'ActiveState'], capture_output=True, text=True, timeout=10)
            running = 'activating' in r.stdout
            try:
                lines = open(os.path.join(LOGS, job + '.log'), errors='replace').read().split('\n')
            except OSError:
                lines = []
        at = 0
        if self.mode != 'process':
            try:
                at = os.path.getmtime(os.path.join(LOGS, job + '.log'))
            except OSError:
                pass
        lines = [l for l in lines if l.strip()]
        end = lines[-1] if lines and lines[-1].startswith('JOB ') else ''
        pct = next((int(l[1:5].strip('% ]')) for l in reversed(lines) if l[:1] == '[' and '%]' in l[:7]), None)
        # "==> [2/4] Building" is a step, and anything else with ==> is a heading
        step = next((m for m in (re.match(r'==> \[(\d+)/(\d+)\] (.*)', l) for l in reversed(lines)) if m), None)
        head = [i for i, l in enumerate(lines) if l.startswith('==> ')]
        if pct is not None and head and not any(l[:1] == '[' and '%]' in l[:7] for l in lines[head[-1]:]):
            pct = None      # that build step is over
        return dict(at=at, step=int(step[1]) if step else None, steps=int(step[2]) if step else None, title=step[3] if step else '', ran=bool(lines), running=running, ok=end == 'JOB OK' and not running, failed=bool(lines) and not running and end != 'JOB OK', percent=pct,
                    log=[l for l in lines if not l.startswith('JOB ')][-200:])


def changes():
    """changes.json: what each version brought, newest first."""
    return _json(os.path.join(HERE, 'changes.json'))


def ready_made():
    """The programs GitHub built, if there are some for this release and this kind of machine."""
    p = _json(os.path.join(HERE, 'programs.json'))
    return (p.get('files') or {}).get({'aarch64': 'arm64', 'x86_64': 'amd64'}.get(os.uname().machine)) if p.get('build') == BUILD else None


def pending(have, installed):
    """(what changed since this build, the programs it touches)"""
    commit, _, n = have.partition('-')
    n = int(n) if n.isdigit() else 0
    new = [c for c in changes().get('programs', []) if commit != COMMIT or c['n'] > n]
    return new, [w for w in installed if commit != COMMIT or any(w in c['in'] for c in new)]


def machine():
    """What this box is, so the page can offer the right choices."""
    try:
        model = open('/proc/device-tree/model').read().strip('\0 \n')
    except OSError:
        model = ''
    try:
        boot = next(open(p).read() for p in ('/boot/firmware/config.txt', '/boot/config.txt') if os.path.exists(p))
    except (StopIteration, OSError):
        boot = ''
    import glob
    return dict(model=model, pi='Raspberry Pi' in model, uart='dtoverlay=disable-bt' in boot and 'enable_uart=1' in boot,
                reboot=os.path.exists('/run/dvm-needs-reboot'), ports=sorted(sum((glob.glob('/dev/' + p) for p in ('ttyAMA*', 'ttyACM*', 'ttyUSB*')), [])))


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVED = '/var/lib/dvm-firmware'


def _read(path, default=''):
    try:
        return open(path, errors='replace').read().strip()
    except OSError:
        return default


def _json(path):
    try:
        return json.loads(_read(path) or '{}')
    except ValueError:
        return {}


def manager_version():
    return dict(commit=_read(os.path.join(HERE, 'VERSION')), date=_read(os.path.join(HERE, 'VERSION_DATE')), source=_read('/opt/dvm/source'), check=_json(os.path.join(LOGS, 'updates.json')))


def firmware():
    """What can be put on a hat, what was saved from it, and what it said last."""
    saved = []
    if os.path.isdir(SAVED):
        for f in sorted(os.listdir(SAVED), reverse=True):
            if re.fullmatch(r'hat-\d{8}-\d{6}\.bin', f):
                saved.append(dict(file=f, text=_read(os.path.join(SAVED, f[:-4] + '.txt'))))
    return dict(_json(os.path.join(HERE, 'firmware', 'firmware.json')), saved=saved[:10], last=_json(os.path.join(SAVED, 'last.json')))


def built(text):
    """The build day in a board's own description, as 2022-03-11."""
    m = re.search(r'\(build [\d:]+ (\w{3}) +(\d+) (\d{4})\)', text or '')
    try:
        return time.strftime('%Y-%m-%d', time.strptime(' '.join(m.groups()), '%b %d %Y')) if m else ''
    except ValueError:
        return ''
