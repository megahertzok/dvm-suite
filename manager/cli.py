#!/usr/bin/env python3
"""sudo dvm-manager COMMAND

  reset-password   set a new sign-in password for the web page
  passkey          make a one-time link that adds a passkey, for remote access
  help             show this

Resetting keeps the keys if they are unlocked, which they are once someone has
signed in since the machine was last powered on. If they are locked, nothing
can open them without the old password, and this says so before it changes
anything.
"""
import getpass, os, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CONF, RUN = os.environ.get('DVM_CONF', '/etc/dvm'), os.environ.get('DVM_RUN', '/run/dvm')
REAL = 'DVM_CONF' not in os.environ       # tests point it somewhere else


def service(action):
    if REAL:
        subprocess.run(['systemctl', action, 'dvm-manager'], check=True)


def ask(prompt):
    return getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline().rstrip('\n')


def reset():
    from dvm_manager import hash_pw
    from dvmm import ekc, vault, yamlform
    from dvmm.app import CRYPTO_PW
    import json
    at = lambda n: os.path.join(CONF, n)
    try:
        settings = json.load(open(at('manager.json')))
    except OSError:
        settings = {}
    if 'admin' not in settings:
        print('No password has been set yet. Open the page and use the setup code:')
        try:
            print('  ' + open(at('setup-code')).read().strip())
        except OSError:
            print('  sudo systemctl restart dvm-manager   makes a new one')
        return 1

    # an unlocked FNE has the key file's password in its settings in memory
    held, keyfile, sealed = None, os.path.exists(at('key_container.ekc')), os.path.exists(at('vault.json'))
    try:
        t = open(os.path.join(RUN, 'fne-config.yml')).read()
        pw = yamlform.get(t, CRYPTO_PW)
        if pw and pw != vault.PLACEHOLDER and yamlform.get(t, 'master.crypto_container.enable'):
            held = str(pw)
            if keyfile:
                ekc.loads(open(at('key_container.ekc'), 'rb').read(), held)
    except OSError:
        pass
    except Exception:
        held = None

    fresh = False
    if held:
        print('The keys are unlocked, so they will be kept.')
    elif sealed or keyfile:
        print('The keys on this machine are LOCKED, and only the old password opens them.\n\n'
              'If you have a backup and remember its password, set a new password here, then use System, Restore.\n'
              'Otherwise every radio needs a new UKEK loaded by keyloader.\n\n'
              'Going on puts the locked key file aside and starts an empty one.')
        if ask('Type START OVER to go on, or press Enter to stop: ') != 'START OVER':
            print('Stopped. Nothing was changed.')
            return 1
        fresh = True
    a = ask('New password (10 characters or more): ')
    if len(a) < 10:
        print('Too short. Nothing was changed.')
        return 1
    if ask('Again: ') != a:
        print('Those did not match. Nothing was changed.')
        return 1

    def write(name, data):
        fd, tmp = tempfile.mkstemp(dir=CONF)
        with os.fdopen(fd, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode()); f.flush(); os.fsync(f.fileno())
        s = os.stat(CONF)
        os.chown(tmp, s.st_uid, s.st_gid); os.chmod(tmp, 0o600); os.replace(tmp, at(name))

    service('stop')
    try:
        if fresh:
            day = time.strftime('%Y%m%d-%H%M%S')
            for n in ('key_container.ekc', 'vault.json'):
                if os.path.exists(at(n)):
                    os.rename(at(n), at(n + '.locked-' + day))
            held = os.urandom(24).hex()
            write('key_container.ekc', ekc.dumps(ekc.empty(), held))
            print('The locked files are kept in %s, ending in .locked-%s.' % (CONF, day))
        if held:
            salt = os.urandom(16)
            write('vault.json', vault.seal(vault.derive(a, salt), salt, held))
        settings['admin'] = hash_pw(a)
        write('manager.json', json.dumps(settings, indent=1))
    finally:
        service('start')
    print('Done. Sign in to the page with the new password.' + (' Then give each radio a new UKEK, under Radios.' if fresh else ''))
    return 0


def passkey():
    from dvmm import passkeys
    import json
    host = (json.load(open(os.path.join(CONF, 'manager.json'))).get('remote') or {}).get('host')
    if not host:
        print('Set up Remote access on the page first. A passkey belongs to that address.')
        return 1

    def write(path, text):
        fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(text)
        s = os.stat(CONF); os.chown(path + '.new', s.st_uid, s.st_gid); os.replace(path + '.new', path)
    print('Open this on the phone or computer you will use. It works once, for 15 minutes:\n\n  ' + passkeys.Store(CONF, write).make_link(host, 'admin'))
    return 0


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) == 2 else 'help'
    jobs = {'reset-password': reset, 'passkey': passkey}
    if cmd not in jobs:
        print(__doc__.strip())
        sys.exit(0 if cmd in ('help', '-h', '--help') else 2)
    if REAL and os.geteuid():
        sys.exit('Run it with sudo:  sudo dvm-manager ' + cmd)
    os.umask(0o077)
    sys.exit(jobs[cmd]())
