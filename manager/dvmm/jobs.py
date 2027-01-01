"""Installs DVM programs and prepares the machine, through the root jobs in dvm-job."""
import os, shutil, subprocess, threading

JOBS = ('install', 'uart', 'reboot')
PROGRAMS = {'fne': 'dvmfne', 'host': 'dvmhost', 'bridge': 'dvmbridge', 'patch': 'dvmpatch'}
LOGS = '/var/log/dvm-job'
COMMIT = 'a5ccc5131cc544fb6c427e288cadc7b0f2c72c4c'      # keep the same as dvm-job
BUILD = COMMIT + '-2'      # the release plus our fixes/, same number as FIXES in dvm-job
RELEASE = '2026-11-28'


class Jobs:
    def __init__(self, mode, bindir, confdir):
        self.mode, self.bindir, self.confdir = mode, bindir, confdir
        self.fake = {}      # process mode: job -> log lines

    def installed(self):
        return [w for w, b in PROGRAMS.items() if os.access(os.path.join(self.bindir, b), os.X_OK)]

    def start(self, job, want=()):
        if job not in JOBS:
            raise ValueError('Unknown job.')
        if job == 'install':
            with open(os.path.join(self.confdir, 'wanted'), 'w') as f:
                f.write(''.join(PROGRAMS[w] + '\n' for w in want))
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
        lines = [l for l in lines if l.strip()]
        end = lines[-1] if lines and lines[-1].startswith('JOB ') else ''
        pct = next((int(l[1:5].strip('% ]')) for l in reversed(lines) if l[:1] == '[' and '%]' in l[:7]), None)
        return dict(running=running, ok=end == 'JOB OK' and not running, failed=bool(lines) and not running and end != 'JOB OK', percent=pct,
                    log=[l for l in lines if not l.startswith('JOB ')][-200:])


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
