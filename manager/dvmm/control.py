"""Every remote command DVM's own tools offer (dvmcmd, sysview, dvmmon), as data.

Each entry: id, program, group, label, note, method, path, fields, flag.
A field is name:type[:choices]. flag 'ask' means confirm first, 'trunk' means it
only matters with a control channel.
"""
import re
RID, PEER = 'dstId:rid', 'peerId:peer?'
G, P = 'GET', 'PUT'
C = [
    ('fne-units', 'fne', 'Reports', 'Registered radios', '', G, '/report-unit-regs', '', ''),
    ('fne-affs', 'fne', 'Reports', 'Affiliations', 'Which radio is on which talkgroup.', G, '/report-affiliations', '', ''),
    ('fne-grants', 'fne', 'Reports', 'Active grants', '', G, '/report-grants', '', ''),
    ('fne-stats', 'fne', 'Reports', 'Counters', '', G, '/stats', '', ''),
    ('fne-health', 'fne', 'Reports', 'Health', '', G, '/health', '', ''),
    ('fne-tree', 'fne', 'Reports', 'FNE tree', 'How linked FNEs connect.', G, '/spanning-tree', '', ''),
    ('fne-ops', 'fne', 'Reports', 'Radio command results', 'Did the radio answer? Last 30.', G, '/rid/operation/last/30', '', ''),
    ('fne-ridstat', 'fne', 'Reports', 'P25 status of one radio', '', G, '/p25/rid/status/{dstId}', RID, ''),
    ('fne-version', 'fne', 'Reports', 'FNE version', '', G, '/version', '', ''),
    ('host-version', 'host', 'Reports', 'dvmhost version', '', G, '/version', '', ''),
    ('host-status', 'host', 'Reports', 'dvmhost status', '', G, '/status', '', ''),
    ('host-vch', 'host', 'Reports', 'Voice channels', '', G, '/voice-ch', '', ''),
    ('host-p25affs', 'host', 'Reports', 'P25 affiliations at this site', '', G, '/p25/report-affiliations', '', ''),
    ('host-dmraffs', 'host', 'Reports', 'DMR affiliations at this site', '', G, '/dmr/report-affiliations', '', ''),
    ('host-nxdnaffs', 'host', 'Reports', 'NXDN affiliations at this site', '', G, '/nxdn/report-affiliations', '', ''),
]
for cid, label, note, extra, flag in (
        ('check', 'Radio check', 'The answer shows under Radio command results.', '', ''), ('page', 'Page', '', '', ''), ('status-query', 'Ask for status', '', '', ''),
        ('message-update', 'Send a status message', '', ' message:int', ''), ('inhibit', 'Inhibit', 'Disables the radio.', '', 'ask'), ('uninhibit', 'Uninhibit', '', '', ''),
        ('dyn-regrp', 'Move to a talkgroup', '', ' tgId:tg', 'ask'), ('dyn-regrp-cancel', 'Cancel the move', '', '', ''),
        ('dyn-regrp-lock', 'Lock its selector', '', '', 'ask'), ('dyn-regrp-unlock', 'Unlock its selector', '', '', ''),
        ('group-aff-req', 'Ask what talkgroup it is on', '', '', ''), ('unit-reg', 'Tell it to register', '', '', '')):
    C.append(('p25-' + cid, 'fne', 'P25 radio commands, for a trunked system', label, note, P, '/p25/rid#command=' + cid, RID + extra + ' ' + PEER, flag))
for cid, label, flag in (('check', 'Radio check', ''), ('page', 'Page', ''), ('inhibit', 'Inhibit', 'ask'), ('uninhibit', 'Uninhibit', '')):
    C.append(('dmr-' + cid, 'fne', 'DMR radio commands', label, '', P, '/dmr/rid#command=' + cid, RID + ' slot:int:1,2 ' + PEER, flag))
for cid, label, note, extra, flag in (
        ('check', 'Radio check', '', '', ''), ('page', 'Page', '', '', ''), ('inhibit', 'Inhibit', 'Disables the radio.', '', 'ask'), ('uninhibit', 'Uninhibit', '', '', ''),
        ('dyn-regrp', 'Move to a talkgroup', '', ' tgId:tg', 'ask'), ('dyn-regrp-cancel', 'Cancel the move', '', '', ''),
        ('dyn-regrp-lock', 'Lock its selector', '', '', 'ask'), ('dyn-regrp-unlock', 'Unlock its selector', '', '', ''),
        ('group-aff-req', 'Ask what talkgroup it is on', '', '', ''), ('unit-reg', 'Tell it to register', '', '', ''),
        ('emerg', 'Send an emergency alarm', 'Radios on the channel will alert.', ' srcId:rid', 'ask')):
    C.append(('site-' + cid, 'host', 'P25 at this site, for a trunked system', label, note, P, '/p25/rid#command=' + cid, RID + extra, flag))
C += [
    ('site-mfid', 'host', 'P25 at this site, for a trunked system', 'Set the manufacturer code', '', P, '/p25/rid#command=p25-setmfid', 'mfId:int', 'ask'),
    ('site-rawtsbk', 'host', 'P25 at this site, for a trunked system', 'Send a raw TSBK', '24 hex characters, straight to the air.', P, '/p25/raw-tsbk', 'tsbk:hex24', 'ask'),
]
for cid, label, flag in (('check', 'Radio check', ''), ('page', 'Page', ''), ('inhibit', 'Inhibit', 'ask'), ('uninhibit', 'Uninhibit', '')):
    C.append(('sitedmr-' + cid, 'host', 'DMR, this site only', label, '', P, '/dmr/rid#command=' + cid, RID + ' slot:int:1,2', flag))
C += [
    ('mode', 'host', 'Site control', 'Set the mode', 'Idle switches by itself. Lockout stops it using the channel.', P, '/mdm/mode', 'mode:pick:idle,lockout,p25,dmr,nxdn', 'ask'),
    ('kill', 'host', 'Site control', 'Shut dvmhost down', 'Waits for the channel to clear. Start it again under System.', P, '/mdm/kill#force=false', '', 'ask'),
    ('kill-now', 'host', 'Site control', 'Shut dvmhost down now', '', P, '/mdm/kill#force=true', '', 'ask'),
    ('rid-on', 'host', 'Site control', 'Allow a radio here', 'Until the next restart.', G, '/rid-whitelist/{dstId}', RID, ''),
    ('rid-off', 'host', 'Site control', 'Block a radio here', 'Until the next restart.', G, '/rid-blacklist/{dstId}', RID, 'ask'),
    ('peer-reset', 'fne', 'Linked machines', 'Reset a site', 'It logs in again.', P, '/peer/reset', 'peerId:peer', 'ask'),
    ('peer-connreset', 'fne', 'Linked machines', 'Reset an upstream FNE link', '', P, '/peer/connreset', 'peerId:peer', 'ask'),
    ('peer-nak', 'fne', 'Linked machines', 'Refuse a site', 'Sends it a refusal by ID.', P, '/peer/nak/byPeerId', 'peerId:peer tag:text reason:int', 'ask'),
    ('peer-nakaddr', 'fne', 'Linked machines', 'Refuse a site by address', '', P, '/peer/nak/byAddress', 'peerId:peer tag:text reason:int address:text port:int', 'ask'),
    ('fne-push', 'fne', 'Reload and counters', 'Push lists to every site now', '', G, '/force-update', '', ''),
    ('fne-rl-tg', 'fne', 'Reload and counters', 'Reload talkgroups', '', G, '/reload-tgs', '', ''),
    ('fne-rl-rid', 'fne', 'Reload and counters', 'Reload radios', '', G, '/reload-rids', '', ''),
    ('fne-rl-peer', 'fne', 'Reload and counters', 'Reload the site list', '', G, '/reload-peers', '', ''),
    ('fne-rl-key', 'fne', 'Reload and counters', 'Reload keys', '', G, '/reload-crypto', '', ''),
    ('fne-z-calls', 'fne', 'Reload and counters', 'Zero total calls', '', G, '/stat-reset-total-calls', '', 'ask'),
    ('fne-z-active', 'fne', 'Reload and counters', 'Zero active calls', '', G, '/stat-reset-active-calls', '', 'ask'),
    ('fne-z-coll', 'fne', 'Reload and counters', 'Zero call collisions', '', G, '/stat-reset-call-collisions', '', 'ask'),
    ('fne-z-sw', 'fne', 'Reload and counters', 'Zero call switches', '', G, '/stat-reset-call-switches', '', 'ask'),
    ('alias-list', 'fne', 'Radio names', 'List radio names', '', G, '/rid/alias/query', '', ''),
    ('alias-add', 'fne', 'Radio names', 'Name a radio', '', P, '/rid/alias/add+/rid/alias/commit', 'rid:rid alias:text', ''),
    ('alias-del', 'fne', 'Radio names', 'Remove a name', '', P, '/rid/alias/delete+/rid/alias/commit', 'rid:rid', ''),
    ('p25-dbg', 'host', 'Detailed logging', 'P25 detail', 'Shows every P25 message in the log.', G, '/p25/debug/{on}/{on}', 'on:onoff', ''),
    ('p25-tsbk', 'host', 'Detailed logging', 'P25 raw signaling', '', G, '/p25/dump-tsbk/{on}', 'on:onoff', ''),
    ('dmr-dbg', 'host', 'Detailed logging', 'DMR detail', '', G, '/dmr/debug/{on}/{on}', 'on:onoff', ''),
    ('dmr-csbk', 'host', 'Detailed logging', 'DMR raw signaling', '', G, '/dmr/dump-csbk/{on}', 'on:onoff', ''),
    ('nxdn-dbg', 'host', 'Detailed logging', 'NXDN detail', '', G, '/nxdn/debug/{on}/{on}', 'on:onoff', ''),
    ('nxdn-rcch', 'host', 'Detailed logging', 'NXDN raw signaling', '', G, '/nxdn/dump-rcch/{on}', 'on:onoff', ''),
    ('permit', 'host', 'Trunking', 'Permit a talkgroup', '', P, '/permit-tg', 'state:mode dstId:tg slot:int:1,2', 'trunk'),
    ('grant', 'host', 'Trunking', 'Grant a talkgroup', '', P, '/grant-tg', 'state:mode srcId:rid dstId:tg slot:int:1,2', 'trunk'),
    ('rel-grants', 'host', 'Trunking', 'Release all grants', '', G, '/release-grants', '', 'trunk'),
    ('rel-affs', 'host', 'Trunking', 'Release all affiliations', '', G, '/release-affs', '', 'trunk'),
    ('p25-cc', 'host', 'Trunking', 'P25 control burst', '', G, '/p25/cc', '', 'trunk'),
    ('p25-ccfb', 'host', 'Trunking', 'P25 control channel fallback', '', G, '/p25/cc-fallback/{on}', 'on:onoff', 'trunk'),
    ('p25-ccon', 'host', 'Trunking', 'P25 control channel on or off', '', G, '/p25/cc-enable', '', 'trunk'),
    ('p25-ccbc', 'host', 'Trunking', 'P25 control broadcast on or off', '', G, '/p25/cc-broadcast', '', 'trunk'),
    ('dmr-beacon', 'host', 'Trunking', 'DMR beacon', '', G, '/dmr/beacon', '', 'trunk'),
    ('dmr-ccon', 'host', 'Trunking', 'DMR control channel on or off', '', G, '/dmr/cc-enable', '', 'trunk'),
    ('dmr-ccbc', 'host', 'Trunking', 'DMR control broadcast on or off', '', G, '/dmr/cc-broadcast', '', 'trunk'),
    ('nxdn-cc', 'host', 'Trunking', 'NXDN control burst', '', G, '/nxdn/cc', '', 'trunk'),
    ('nxdn-ccon', 'host', 'Trunking', 'NXDN control channel on or off', '', G, '/nxdn/cc-enable', '', 'trunk'),
    ('adj-list', 'fne', 'Trunking', 'Neighbor site map', '', G, '/adjmap/list', '', 'trunk'),
    ('adj-add', 'fne', 'Trunking', 'Add to the neighbor map', '', P, '/adjmap/add+/adjmap/commit', 'peerId:peer neighbors:ints', 'trunk'),
    ('adj-del', 'fne', 'Trunking', 'Remove from the neighbor map', '', P, '/adjmap/delete+/adjmap/commit', 'peerId:peer', 'trunk'),
]
BY = {c[0]: c for c in C}
NAMES = dict(dstId='Radio ID', srcId='From radio ID', rid='Radio ID', tgId='Talkgroup', peerId='Site ID', slot='Slot', message='Message number', mfId='Manufacturer code', tsbk='TSBK (hex)',
             mode='Mode', tag='Tag', reason='Reason number', address='IP address', port='Port', state='System', on='', neighbors='Neighbor site IDs', alias='Name')


def fields(c):
    out = []
    for f in c[7].split():
        n, t, *ch = f.split(':')
        out.append(dict(name=n, dual=t.rstrip('?') in ('rid', 'tg', 'peer') or n == 'mfId', type=t.rstrip('?'), optional=t.endswith('?'), choices=ch[0].split(',') if ch else [], label='Talkgroup' if n == 'dstId' and t == 'tg' else NAMES.get(n, n)))
    return out


def catalog(roles):
    return [dict(id=c[0], on=c[1], group=c[2], label=c[3], note=c[4], fields=fields(c), flag=c[8]) for c in C if c[1] in roles]


def request(cid, vals):
    """(program, method, paths, body) for one command, every value checked."""
    c = BY.get(cid)
    if not c:
        raise ValueError('Unknown command.')
    path, _, fixed = c[6].partition('#')
    body = {}
    for kv in filter(None, fixed.split('&')):
        k, v = kv.split('=')
        body[k] = v == 'true' if v in ('true', 'false') else v
    for f in fields(c):
        v, t, name = vals.get(f['name']), f['type'], f['label'] or 'Setting'
        if v in (None, ''):
            if f['optional']:
                continue
            raise ValueError(name + ' is needed.')
        if t == 'onoff':
            v = 1 if v in (True, 1, '1', 'true') else 0
        elif t == 'mode':
            v = dict(dmr=1, p25=2, nxdn=3).get(str(v).lower()) or _bad(name)
        elif t == 'pick':
            v = v if v in f['choices'] else _bad(name)
        elif t == 'hex24':
            v = v if re.fullmatch(r'[0-9A-Fa-f]{24}', str(v)) else _bad(name)
        elif t == 'text':
            v = str(v) if re.fullmatch(r'[^",\\\x00-\x1f]{1,64}', str(v)) else _bad(name)
        elif t == 'ints':
            v = [int(x) for x in re.findall(r'\d+', str(v))]
        else:
            hi = dict(rid=16777215, tg=16777215, peer=999999999).get(t, 65535)
            v = int(v) if re.fullmatch(r'\d{1,9}', str(v)) and int(v) <= hi and (not f['choices'] or str(v) in f['choices']) else _bad(name)
        body[f['name']] = v
    if c[5] == 'GET':
        return c[1], 'GET', [path.format(**body)], None
    return c[1], 'PUT', path.split('+'), body


def _bad(name):
    raise ValueError(name + ' is not valid.')
