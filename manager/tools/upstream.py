#!/usr/bin/env python3
"""Compares a DVMProject release with what DVM Manager covers.

  upstream.py baseline DVMHOST_DIR    write tools/upstream.json for the release we ship
  upstream.py compare  DVMHOST_DIR    print a report in Markdown; exit 3 if something needs work
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from dvmm import control, yamlform                                   # noqa: E402
SAVED = os.path.join(HERE, 'tools', 'upstream.json')
CONFIGS = {'dvmhost': 'config.example.yml', 'FNE': 'fne-config.example.yml', 'bridge': 'bridge-config.example.yml', 'patch': 'patch-config.example.yml'}


def rd(d, *p):
    try:
        return open(os.path.join(d, *p), errors='replace').read()
    except OSError:
        return ''


def inventory(d):
    out = {}
    for side in ('fne', 'host'):
        t = rd(d, 'src', side, 'restapi', 'RESTDefines.h')
        out['%s endpoints' % side] = sorted({re.sub(r'/$', '', p) for p in re.findall(r'#define\s+\w*(?:GET|PUT)_\w+\s+"\^?(/[a-zA-Z0-9/-]+)', t)})
        out['%s radio commands' % side] = sorted(re.findall(r'#define\s+RID_CMD_\w+\s+"([^"]+)"', t))
    out['dvmcmd commands'] = sorted(set(re.findall(r'#define\s+RCD_(?!MODE_OPT)\w+\s+"([^"]+)"', rd(d, 'src', 'remote', 'RESTClientMain.cpp'))))
    for name, f in CONFIGS.items():
        out[name + ' settings'] = sorted(i['path'] for i in yamlform.parse(rd(d, 'configs', f)) if i['kind'] != 'section')
    cal = rd(d, 'src', 'host', 'calibrate', 'HostCal.cpp')
    out['calibration keys'] = sorted(set(re.findall(r"^\s+case '(.)':", cal, re.M)))
    out['programs'] = sorted(set(re.findall(r'add_executable\((\w+)', rd(d, 'src', 'CMakeLists.txt'))))
    for f in ('rid_acl', 'peer_list'):
        out[f + ' columns'] = re.findall(r'^#\s+\* ([A-Z][A-Z \-]+?)\s+\[', rd(d, 'configs', f + '.example.dat'), re.M)
    # rekey log lines: the Rekeying page is built from these
    out['rekey log lines'] = sorted(set(re.findall(r'Log\w+\(LOG_P25, P25_KMM_STR "([^"]+)"', rd(d, 'src', 'fne', 'network', 'P25OTARService.cpp'))))
    return out


def covered():
    """Endpoints the page can reach, and the ones it uses itself."""
    src = ''.join(open(os.path.join(HERE, 'dvmm', f)).read() for f in os.listdir(os.path.join(HERE, 'dvmm')) if f.endswith('.py'))
    paths = set()
    for c in control.C:
        paths |= {re.sub(r'/?\{.*', '', p) for p in c[6].partition('#')[0].split('+')}
    return paths | {re.sub(r'/$', '', p) for p in re.findall(r"'(/[a-z0-9-]+(?:/[a-zA-Z0-9-]+)*/?)", src)}


def compare(d):
    old, new, L, work = json.load(open(SAVED)), inventory(d), [], 0
    what = {'fne endpoints': 'Needs an entry in `dvmm/control.py`.', 'host endpoints': 'Needs an entry in `dvmm/control.py`.', 'fne radio commands': 'Needs an entry in `dvmm/control.py`.',
            'host radio commands': 'Needs an entry in `dvmm/control.py`.', 'dvmcmd commands': 'Check that Controls has the same thing.', 'calibration keys': 'Needs a button on the Calibrate page.',
            'programs': 'Decide whether DVM Manager should install and run it.', 'rekey log lines': 'The Rekeying page reads these. Check the patterns in `dvmm/events.py`.',
            'rid_acl columns': 'The Radios page writes this file.', 'peer_list columns': 'The Network page writes this file.'}
    for k, v in new.items():
        was = old.get(k, [])
        add, gone = [x for x in v if x not in was], [x for x in was if x not in v]
        if not add and not gone:
            continue
        L += ['', '### ' + k[0].upper() + k[1:], '']
        L += ['- New: `%s`' % x for x in add] + ['- Gone: `%s`' % x for x in gone]
        if k.endswith('settings'):
            L += ['', 'New settings show up by themselves under Settings on new installs, once the file in `templates/` is updated. Give one its own control if people will need it often.']
            work += len(gone)
        else:
            L += ['', what.get(k, '')]
            work += len(add) + len(gone)
    miss = sorted(p for side in ('fne', 'host') for p in new[side + ' endpoints'] if p not in covered() and p not in IGNORE)
    if miss:
        work += len(miss)
        L += ['', '### DVM offers these, and the page does not use them', ''] + ['- `%s`' % p for p in miss]
    asm = rd(d, 'src', 'common', 'p25', 'data', 'Assembler.cpp')
    m = re.search(r'^UInt8Array Assembler::assemble\(.*?^}', asm, re.M | re.S)
    fixed = not (m and 'assert(pduUserData != nullptr);' in m.group(0))
    L += ['', '### The crash fix', '', 'DVM fixed the IP data crash itself, so `fixes/1-fne-ip-data-crash.patch` can go.' if fixed else 'DVM still has the IP data crash. `fixes/1-fne-ip-data-crash.patch` is still needed.']
    tx = re.search(r'^bool Data::writeRF_PDU\(.*?^}', rd(d, 'src', 'host', 'p25', 'packet', 'Data.cpp'), re.M | re.S)
    L += ['', '### The simplex data fix', '', 'DVM still sends no data on a simplex board. `fixes/2-simplex-data-transmit.patch` is still needed.' if tx and 'if (m_p25->m_duplex)' in tx.group(0) else 'DVM seems to send data on a simplex board now. Check, then drop `fixes/2-simplex-data-transmit.patch`.']
    return '\n'.join(L).strip(), work


# /auth is sign-in. The radio and site lists are edited as files and then reloaded,
# which covers the add, delete, query and commit calls.
IGNORE = {'/auth', '/peer/add', '/peer/commit', '/peer/count', '/peer/delete', '/peer/list', '/rid/add', '/rid/commit', '/rid/delete', '/rid/query',
          '/rid/operation', '/rid/operation/last'}

if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('baseline', 'compare'):
        raise SystemExit(__doc__)
    if not rd(sys.argv[2], 'src', 'fne', 'restapi', 'RESTDefines.h'):
        raise SystemExit('That is not a dvmhost source folder, or DVM moved its files.')
    if sys.argv[1] == 'baseline':
        json.dump(inventory(sys.argv[2]), open(SAVED, 'w'), indent=1)
        print('Saved.')
    else:
        text, work = compare(sys.argv[2])
        print(text)
        raise SystemExit(3 if work else 0)
