#!/usr/bin/env python3
"""sudo dvm-manager reset-password: keeps unlocked keys, and never changes anything by surprise."""
import json, os, subprocess, sys, tempfile
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, here)
from dvm_manager import check_pw, hash_pw
from dvmm import ekc, vault
OLD, NEW = 'old password 1', 'new password 2'


def machine(unlocked):
    d = tempfile.mkdtemp(); c, r = d + '/etc', d + '/run'; os.makedirs(c); os.makedirs(r)
    json.dump(dict(admin=hash_pw(OLD), role='both', name='X'), open(c + '/manager.json', 'w'))
    salt = os.urandom(16); open(c + '/vault.json', 'w').write(vault.seal(vault.derive(OLD, salt), salt, 'K' * 64))
    open(c + '/key_container.ekc', 'wb').write(ekc.dumps(ekc.empty(), 'K' * 64))
    on = 'true' if unlocked else 'false'
    open(r + '/fne-config.yml', 'w').write('master:\n  crypto_container:\n    enable: %s\n    password: "%s"\n' % (on, 'K' * 64 if unlocked else vault.PLACEHOLDER))
    return c, r


def run(c, r, typed):
    return subprocess.run([sys.executable, '-I', here + '/cli.py', 'reset-password'], input=typed, capture_output=True, text=True, env=dict(os.environ, DVM_CONF=c, DVM_RUN=r))


rd = lambda p: open(p, 'rb').read()
c, r = machine(True); p = run(c, r, NEW + '\n' + NEW + '\n'); s = json.load(open(c + '/manager.json'))
assert p.returncode == 0 and 'will be kept' in p.stdout, p
assert check_pw(NEW, s['admin']) and s['role'] == 'both', s
got = vault.unseal(open(c + '/vault.json').read(), NEW); assert got and got[2] == 'K' * 64 and ekc.loads(rd(c + '/key_container.ekc'), got[2]) is not None
assert not vault.unseal(open(c + '/vault.json').read(), OLD)
assert all(os.stat(c + '/' + f).st_mode & 0o77 == 0 for f in ('manager.json', 'vault.json')) and NEW not in p.stdout + p.stderr
print('ok   unlocked keys are kept')
for typed, unlocked in (('short\n', True), (NEW + '\nother password\n', True), ('\n', False), ('yes\n', False)):
    c, r = machine(unlocked); was = {f: rd(c + '/' + f) for f in os.listdir(c)}; p = run(c, r, typed)
    assert p.returncode == 1 and 'Nothing was changed' in p.stdout and {f: rd(c + '/' + f) for f in os.listdir(c)} == was, (typed, p)
print('ok   it changes nothing unless it finishes')
c, r = machine(False); p = run(c, r, 'START OVER\n' + NEW + '\n' + NEW + '\n'); got = vault.unseal(open(c + '/vault.json').read(), NEW)
assert p.returncode == 0 and got and ekc.listing(ekc.loads(rd(c + '/key_container.ekc'), got[2])) == [], p
old = [f for f in os.listdir(c) if '.locked-' in f]; v = [f for f in old if f.startswith('vault')][0]
assert len(old) == 2 and vault.unseal(open(c + '/' + v).read(), OLD)[2] == 'K' * 64, old
print('ok   locked keys are put aside, and the old password still opens them')
