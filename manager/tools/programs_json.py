#!/usr/bin/env python3
"""programs_json.py FOLDER: make programs.json from the .tar.gz files GitHub built.

It holds the SHA-256 of each download. Machines refuse a file that does not
match, so look at the build before committing this.
"""
import glob, hashlib, json, os, re, sys
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
job = open(here + '/dvm-job').read()
build = re.search(r'^DVM_COMMIT=(\w+)', job, re.M)[1] + '-' + re.search(r'^FIXES=(\d+)', job, re.M)[1]
tag = 'programs-%s-%s' % (build[:8], build.split('-')[1])
files = {}
for f in sorted(glob.glob(sys.argv[1] + '/dvm-*.tar.gz')):
    b = open(f, 'rb').read()
    files[re.search(r'dvm-(\w+)\.tar', f)[1]] = dict(url='https://github.com/megahertzok/dvm-suite/releases/download/%s/%s' % (tag, os.path.basename(f)), size=len(b), sha256=hashlib.sha256(b).hexdigest())
assert files, 'no dvm-*.tar.gz there'
print(json.dumps(dict(build=build, files=files), indent=1))
