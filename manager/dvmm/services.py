"""Start, stop and check dvmfne and dvmhost.

Normally through systemd. 'process' mode runs the programs directly and is used
for bench tests on a machine without systemd.
"""
import os, subprocess

UNITS = {'fne': 'dvmfne', 'host': 'dvmhost', 'bridge': 'dvmbridge', 'patch': 'dvmpatch'}


class Services:
    def __init__(self, mode, bindir, confdir, rundir):
        self.mode, self.bindir, self.confdir, self.rundir, self.procs = mode, bindir, confdir, rundir, {}

    def _conf(self, which):
        return os.path.join(self.rundir, 'fne-config.yml') if which == 'fne' else os.path.join(self.confdir, {'host': 'config.yml'}.get(which, which + '-config.yml'))

    def status(self, which):
        unit = UNITS[which]
        if self.mode == 'process':
            p = self.procs.get(which)
            run = p is not None and p.poll() is None
            return dict(running=run, state='active' if run else 'stopped', enabled=False,
                        exit=None if p is None or run else p.returncode)
        r = subprocess.run(['systemctl', 'show', unit, '-p', 'ActiveState,SubState,UnitFileState,NRestarts,ExecMainStatus'],
                           capture_output=True, text=True, timeout=10)
        d = dict(x.split('=', 1) for x in r.stdout.split('\n') if '=' in x)
        return dict(running=d.get('ActiveState') == 'active', state=d.get('SubState') or d.get('ActiveState', 'unknown'),
                    enabled=d.get('UnitFileState') == 'enabled', restarts=int(d.get('NRestarts') or 0),
                    exit=d.get('ExecMainStatus'))

    def act(self, which, action):
        if which not in UNITS or action not in ('start', 'stop', 'restart'):
            raise ValueError('Unknown service action.')
        if self.mode == 'process':
            p = self.procs.get(which)
            if action in ('stop', 'restart') and p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(8)
                except subprocess.TimeoutExpired:
                    p.kill(); p.wait()
            if action in ('start', 'restart') and not self.status(which)['running']:
                self.procs[which] = subprocess.Popen([os.path.join(self.bindir, UNITS[which]), '-f', '-c', self._conf(which)],
                                                     cwd=self.confdir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        r = subprocess.run(['sudo', '-n', '/usr/bin/systemctl', action, UNITS[which]], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise RuntimeError((r.stderr or 'systemctl failed').strip().split('\n')[-1])

    def stop_all(self):
        for w in list(self.procs):
            self.act(w, 'stop')
