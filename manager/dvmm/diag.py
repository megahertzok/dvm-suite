"""The diagnosis chain: each link between a radio and its keys, checked in order."""
import glob, os, re, time
from . import yamlform
from .base import both


def item(id, title, state, detail, fix='', go=''):
    return dict(id=id, title=title, state=state, detail=detail, fix=fix, go=go)


def ago(t):
    s = max(0, int(time.time() - t))
    return '%d s ago' % s if s < 90 else '%d min ago' % (s // 60) if s < 5400 else '%d h ago' % (s // 3600)


def _serial_console(port):
    try:
        cmd = open('/proc/cmdline').read()
    except OSError:
        return False
    return 'ttyAMA0' in port and bool(re.search(r'console=(serial0|ttyAMA0)', cmd))


def host_chain(app, live):
    ev, out = app.events, []
    text = app.read_conf('host')
    if not text:
        return [item('setup', 'Hotspot', 'fail', 'Not set up yet.', 'Run setup first.', 'setup')]
    ptype = yamlform.get(text, 'system.modem.protocol.type')
    port = str(yamlform.get(text, 'system.modem.protocol.uart.port') or '')
    if ptype == 'null':
        out.append(item('port', 'Hotspot board', 'warn', 'Running with no radio hardware (modem type is "null").',
                        'Set the modem type to "uart" on the Channel page to use the board.', 'channel'))
    elif not os.path.exists(port):
        have = ', '.join(sorted(glob.glob('/dev/ttyAMA*') + glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*'))) or 'none'
        out.append(item('port', 'Hotspot board', 'fail', 'Serial port %s does not exist. Ports on this machine: %s.' % (port, have),
                        'Seat the board on the pins, run the installer with --uart to free the Pi\'s serial port, then reboot.', 'channel'))
    elif _serial_console(port):
        out.append(item('port', 'Hotspot board', 'fail', 'Linux is using %s as a login console, so dvmhost cannot.' % port,
                        'Run the installer with --uart, then reboot.', 'system'))
    elif not os.access(port, os.R_OK | os.W_OK):
        out.append(item('port', 'Hotspot board', 'fail', 'No permission to open %s.' % port, 'Add the dvm user to the dialout group and restart.', 'system'))
    else:
        out.append(item('port', 'Hotspot board', 'ok', 'Serial port %s is there and usable.' % port))

    svc = app.services.status('host')
    err = ev.last.get('host_error')
    if not svc['running']:
        out.append(item('svc', 'dvmhost', 'fail', 'Not running.' + (' Last error: ' + err[1] if err else ''), 'Start it. If it stops again, the last log lines say why.', 'logs'))
        out += [item('modem', 'Modem firmware', 'off', 'Waiting on dvmhost.'), item('link', 'Link to the FNE', 'off', 'Waiting on dvmhost.'),
                item('rf', 'Hearing a radio', 'off', 'Waiting on dvmhost.')]
        return out
    out.append(item('svc', 'dvmhost', 'ok', 'Running.'))

    st, merr = live.get('host'), ev.last.get('modem_error')
    if st:
        mod = st.get('modem') or {}
        if ptype == 'null':
            out.append(item('modem', 'Modem firmware', 'warn', 'Simulated modem. Nothing goes on the air.'))
        elif mod.get('protoVer'):
            out.append(item('modem', 'Modem firmware', 'ok', 'Board answers. Firmware protocol %s, tuned to %.5f MHz receive, %.5f MHz transmit.' % (
                mod['protoVer'], mod.get('rxFrequencyEffective', 0) / 1e6, mod.get('txFrequencyEffective', 0) / 1e6)))
        else:
            out.append(item('modem', 'Modem firmware', 'fail', merr[1] if merr else 'The board is not answering.', 'It may still have stock MMDVM firmware. Use "Identify the board" on the Channel page.', 'channel'))
    elif merr:
        out.append(item('modem', 'Modem firmware', 'fail', merr[1], 'Use "Identify the board" on the Channel page to see what firmware is on it.', 'channel'))
    else:
        out.append(item('modem', 'Modem firmware', 'wait', live.get('host_err') or 'Starting up.'))

    nerr = ev.last.get('net_error')
    linked = live.get('host_linked')
    where = '%s:%s' % (yamlform.get(text, 'network.address'), yamlform.get(text, 'network.port'))
    if linked:
        out.append(item('link', 'Link to the FNE', 'ok', 'Logged in to %s.' % where))
    elif linked is None and not nerr:
        out.append(item('link', 'Link to the FNE', 'wait', 'Cannot see the far FNE from here. No link errors logged for %s.' % where))
    else:
        out.append(item('link', 'Link to the FNE', 'fail', nerr[1] if nerr else 'Not logged in to %s.' % where,
                        'Check the address, that UDP %s is open, and that the link password and link encryption match on both ends.' % yamlform.get(text, 'network.port'), 'channel'))

    rf = ev.last.get('rf')
    q = ev.quality[-1] if ev.quality else None
    if not rf:
        nac = yamlform.get(text, 'system.config.nac')
        out.append(item('rf', 'Hearing a radio', 'wait', 'Nothing heard yet. Key up a radio.',
                        'If it stays quiet: check frequency, NAC %s, and the tuning offset on the Channel page.' % both(int(str(nac), 16), 3), 'channel'))
    elif q and q['ber'] > 5:
        out.append(item('rf', 'Hearing a radio', 'fail', 'Heard %s, but the error rate is %.1f%%.' % (ago(rf), q['ber']), 'Adjust the receive offset until it drops under 1%.', 'channel'))
    elif q and q['ber'] > 1.5:
        out.append(item('rf', 'Hearing a radio', 'warn', 'Heard %s. Error rate %.1f%% is usable but high.' % (ago(rf), q['ber']), 'Nudge the receive offset. Key data is less forgiving than voice.', 'channel'))
    else:
        out.append(item('rf', 'Hearing a radio', 'ok', 'Heard %s%s.' % (ago(rf), ', error rate %.1f%%' % q['ber'] if q else '')))
    return out


def fne_chain(app, live):
    ev, out = app.events, []
    text = app.read_conf('fne')
    if not text:
        return [item('setup', 'FNE', 'fail', 'Not set up yet.', 'Run setup first.', 'setup')]
    svc = app.services.status('fne')
    err = next((r['text'] for r in reversed(ev.lines['fne']) if r['lvl'] in 'EF' and r['lvl']), '')
    if not svc['running']:
        out.append(item('fne', 'FNE', 'fail', 'Not running.' + (' Last error: ' + err if err else ''), 'Start it. If it stops again, the last log lines say why.', 'logs'))
    elif live.get('health'):
        h = live['health']
        # an empty radio or site list is reported further down the chain
        why = [str(r) for r in h.get('reasons', []) if not re.search(r'no (radio IDs|peers) are defined|no peers', str(r))]
        out.append(item('fne', 'FNE', 'warn' if why else 'ok', 'Running: ' + '; '.join(why) if why else 'Running and healthy.'))
    else:
        out.append(item('fne', 'FNE', 'wait', live.get('fne_err') or 'Starting up.'))
    peers = live.get('peers') or []
    up = [p for p in peers if p.get('connected')]
    out.append(item('sites', 'Sites connected', 'ok' if up else 'wait', '%d site(s) logged in.' % len(up) if up else 'No hotspot or repeater has logged in.',
                    '' if up else 'Check the link on the hotspot side.', 'network'))
    g = lambda p: yamlform.get(text, p)
    if app.locked():
        out.append(item('kmf', 'KMF keys', 'fail', 'Locked since the last power-up. Voice still works, rekeying does not.', 'Sign out and back in to unlock the keys.', 'signout'))
        return out
    if g('master.packetData.disablePacketData'):
        out.append(item('data', 'Packet data', 'fail', 'Turned off, so key messages are dropped.', 'Turn it on under Settings, master.packetData.', 'settings'))
    elif ev.last.get('rf_data') or any(r.get('registered') for r in ev.radios.values()) or ev.sessions:
        out.append(item('data', 'Packet data', 'ok', 'Data from a radio has come through.'))
    else:
        out.append(item('data', 'Packet data', 'wait', 'On, but no radio has sent data yet.', 'In the radio: turn on packet data for the channel and set it to register for data.'))
    if not g('master.kmf.enable') or not g('master.crypto_container.enable'):
        out.append(item('kmf', 'KMF', 'fail', 'Turned off.', 'Turn on rekeying on the Network page.', 'network'))
        return out
    try:
        keys = app.keys_list()
    except Exception as e:
        out.append(item('kmf', 'KMF keys', 'fail', str(e), 'Import the key file again or fix its password.', 'keys'))
        return out
    teks = [k for k in keys if k['kind'] == 'TEK' and k['alg'] == 0x84]
    ukeks = {k['rsi'] for k in keys if k['kind'] == 'UKEK'}
    if not teks:
        out.append(item('kmf', 'KMF keys', 'fail', 'No AES-256 voice key to hand out.', 'Add one under Keys.', 'keys'))
    elif not ukeks:
        out.append(item('kmf', 'KMF keys', 'fail', '%d voice key(s), but no UKEK.' % len(teks), 'Add a UKEK for each radio under Keys.', 'keys'))
    else:
        out.append(item('kmf', 'KMF keys', 'ok', '%d voice key(s), %d UKEK(s). KMF ID %s.' % (len(teks), len(ukeks), g('master.kmf.rsi'))))
    ready = [r for r in app.radios_list() if r['ready']]
    out.append(item('radio', 'Radios cleared to rekey', 'ok' if ready else 'fail', ', '.join('%s%s' % (r['rid'], ' ' + r['alias'] if r['alias'] else '') for r in ready[:6]) if ready else 'None yet.',
                    '' if ready else 'A radio needs to be enabled, allowed to rekey, and have its own UKEK.', 'radios'))
    rk = ev.rekeys()
    if not rk:
        out.append(item('rekey', 'Last rekey', 'wait', 'No radio has asked for a rekey yet.', 'Use the rekey request option in the radio menu.', 'rekey'))
    else:
        r = rk[0]
        last = r['steps'][-1]
        bad = next((s for s in reversed(r['steps']) if s['state'] == 'fail'), last)
        if r['result'] == 'ok':
            out.append(item('rekey', 'Last rekey', 'ok', 'Radio %s finished %s.' % (r['rid'], ago(r['updated'])), '', 'rekey'))
        elif r['result'] == 'wait':
            out.append(item('rekey', 'Last rekey', 'wait', 'Radio %s: %s.' % (r['rid'], last['title']), '', 'rekey'))
        else:
            d = bad if r['result'] == 'fail' else last
            out.append(item('rekey', 'Last rekey', 'fail', 'Radio %s: %s.' % (r['rid'], d['title']), d['fix'] or 'The exchange went quiet here. Check signal and tuning.', 'rekey'))
    return out


def audit(app):
    """Settings that are legal but will bite."""
    out = []
    add = lambda sev, text, go: out.append(dict(state=sev, text=text, go=go))
    f, h = app.read_conf('fne'), app.read_conf('host')
    if h:
        g = lambda p: yamlform.get(h, p)
        if g('iAgreeNotToBeStupid') is not True:
            add('fail', 'dvmhost will not start until its license terms are accepted.', 'setup')
        for p in ('p25', 'dmr'):
            if g('protocols.%s.control.enable' % p):
                add('warn', '%s control channel is on. That is trunking, and you run conventional.' % p.upper(), 'settings')
        on = [p for p in ('p25', 'dmr', 'nxdn') if g('protocols.%s.enable' % p)]
        if len(on) > 1:
            add('warn', 'More than one mode is on. A hotspot board does one at a time.', 'settings')
        if g('system.modem.protocol.type') != 'null' and g('system.duplex'):
            add('warn', 'Duplex is on. Single-antenna hotspot boards are simplex.', 'channel')
        if g('network.password') in ('PASSWORD', 'RPT1234'):
            add('warn', 'The link password is still the DVM default.', 'settings')
    if f:
        g = lambda p: yamlform.get(f, p)
        if g('master.password') in ('PASSWORD', 'RPT1234'):
            add('warn', 'The FNE link password is still the DVM default.', 'settings')
        if str(g('master.kmf.presharedKey')).startswith('0001020304'):
            add('warn', 'The KMF preshared key is still the DVM default.', 'settings')
        if g('system.restAddress') not in ('127.0.0.1', 'localhost', None):
            add('warn', 'The FNE control port is open to the network. Keep it on 127.0.0.1.', 'settings')
        if g('master.encrypted') is False and app.settings.get('role') == 'fne':
            add('warn', 'The link between sites and this FNE is not encrypted.', 'network')
        if g('master.kmf.enable') and bool(g('vtun.enable')) != bool(g('master.kmf.otarPort')):
            add('warn', 'Rekeying over IP is only half on. Save it again on the Network page.', 'network')
        if app.over_ip():
            bare = [str(r['rid']) for r in app.radios_list() if r.get('canRekey') and not r['ip']]
            if bare:
                add('warn', 'No IP address for radio %s, so it cannot rekey over IP.' % ', '.join(bare[:5]), 'radios')
    return out
