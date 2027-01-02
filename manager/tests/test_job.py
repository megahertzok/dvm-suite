#!/usr/bin/env python3
"""The update check and the update itself, run for real against a small git repo.
bash -n cannot see mistakes in the Python inside dvm-job, so this does."""
import json, os, re, shutil, subprocess, sys, tempfile
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
job = open(here + '/dvm-job').read()
for i, code in enumerate(re.findall(r"<<'PY'\n(.*?)\nPY\n", job, re.S)):
    compile(code, 'python block %d in dvm-job' % (i + 1), 'exec')
print('ok   the Python in dvm-job compiles')
T = tempfile.mkdtemp()
sh = lambda c, **k: subprocess.run(c, shell=True, check=True, capture_output=True, text=True, **k).stdout.strip()
G = 'git -c user.name=t -c user.email=t@t '
up, box = T + '/up', T + '/box'
shutil.copytree(here, up + '/manager', ignore=shutil.ignore_patterns('__pycache__', 'firmware'))
open(up + '/manager/install.sh', 'w').write('#!/bin/sh\necho installer ran\n')
sh(G + 'init -q -b b && ' + G + 'add -A && ' + G + 'commit -qm first', cwd=up)
sh('git clone -q %s %s' % (up, box))
old = sh('git rev-parse HEAD', cwd=up)
c = json.load(open(up + '/manager/changes.json')); n = max(x['n'] for x in c['manager'])
c['manager'].insert(0, dict(n=n + 1, date='2030-01-01', items=[['New', 'Something']])); json.dump(c, open(up + '/manager/changes.json', 'w'))
sh(G + 'commit -qam second', cwd=up)
# the same script, pointed at folders of its own
inst = T + '/opt/manager'; shutil.copytree(box + '/manager', inst); open(inst + '/VERSION', 'w').write(old)
open(T + '/opt/source', 'w').write(box + '/manager')
s = open(inst + '/dvm-job').read().replace('/opt/dvm/', T + '/opt/').replace('/var/log/dvm-job', T + '/log').replace('[ "$OWNER" = root ] ||', 'true ||').replace('sudo -H -u "$OWNER" env', 'env')
s = s.replace('git ls-remote "$DVM_REPO"', 'true "$DVM_REPO"'); open(inst + '/dvm-job', 'w').write(s)


def run(name):
    subprocess.run(['bash', inst + '/dvm-job', name]); t = open(T + '/log/%s.log' % name).read(); assert t.rstrip().endswith('JOB OK'), t
    return t


run('check'); u = json.load(open(T + '/log/updates.json'))
assert u['update'] and u['changes'] == ['second'] and [x['n'] for x in u['new']] == [n + 1] and u['programs'] == [], u
print('ok   the check finds a newer version, and what is new in it')
assert 'installer ran' in run('manager') and sh('git log -1 --format=%s', cwd=box) == 'second'
print('ok   the update gets it and runs its installer')
open(inst + '/VERSION', 'w').write(sh('git rev-parse HEAD', cwd=up)); run('check')
assert json.load(open(T + '/log/updates.json'))['update'] is False
print('ok   then it says up to date')
