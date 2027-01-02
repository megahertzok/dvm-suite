"""The fleet: many radios, keys and talkgroups at once, radio commands, rekeys that wait
for a radio to be heard, and the shape of the settings pages.

Mixed into App. Everything here works on the files and REST calls App already has.
"""
import re, threading, time, traceback
from . import control, yamlform
from .base import UserError, _int
from .rest import RestError

RETRY_GAP = 600          # Motorola's KMF offers a radio one retry per 10 minutes, once it is heard; settings['retryMinutes'] overrides it
COMMANDS = {'check': 'Radio check', 'page': 'Call alert', 'monitor': 'Radio monitor', 'inhibit': 'Inhibit', 'uninhibit': 'Uninhibit', 'status-query': 'Status query', 'rekey': 'Rekey'}
# what DVM's REST API calls each one
REST_NAMES = {'monitor': 'radio-monitor'}
ACRONYMS = {'nac', 'rssi', 'tx', 'rx', 'id', 'ip', 'udp', 'tcp', 'rest', 'rpc', 'ssl', 'kmf', 'dmr', 'p25', 'nxdn', 'cw', 'tsbk', 'cc', 'tdma', 'fdma', 'otar', 'psk', 'mac', 'ha',
            'acl', 'rid', 'tg', 'tgid', 'mfid', 'ber', 'dc', 'afc', 'tsdu', 'pdu', 'lc', 'rf', 'ptt', 'cos', 'cor', 'uart', 'csbk', 'rcch', 'lcn', 'gps', 'ssid', 'api', 'sdr', 'fne', 'dfsi', 'tia'}
# Where a setting belongs on the page, by the start of its path. First match wins.
CATS = {
    'fne': [
        ('Keys and rekeying', ('master.kmf.', 'master.crypto_container.'), 'ekcset', 'Key settings'),
        ('Lists and files', ('master.talkgroup_rules.', 'system.radio_id.', 'system.radio_alias.', 'system.peer_acl.', 'master.adj_site_map.', 'system.sendTalkgroups', 'system.aclRuleUpdateTime', 'system.peerLinkSaveACL'), 'radios', 'Radios and Talkgroups'),
        ('Logging', ('log.', 'master.verbose', 'master.packetDump', 'master.debug', 'master.logDenials', 'master.logUpstream', 'master.logSpanningTree', 'system.logActivityToLog', 'system.restDebug', 'system.allowActivityTransfer', 'system.allowDiagnosticTransfer'), '', ''),
        ('Sites and links', ('master.address', 'master.port', 'master.password', 'master.encrypted', 'master.presharedKey', 'master.connectionLimit', 'master.workers', 'master.reportPeerPing', 'master.jitterBuffer', 'master.ha.', 'system.pingTime', 'system.maxMissedPings', 'master.enableSpanningTree', 'master.spanningTreeFastReconnect', 'master.maskOutbound', 'master.filterTerminators'), '', ''),
        ('Parrot', ('master.parrot',), '', ''),
        ('Patches', ('master.patchStatus.',), '', ''),
        ('Packet data', ('master.packetData.', 'vtun.'), '', ''),
        ('Metrics', ('master.metrics.',), '', ''),
        ('REST API', ('system.rest',), '', ''),
        ('Calls and traffic', ('master.allow', 'master.restrictGrant', 'master.disallow', 'master.enableRIDInCallCtrl', 'master.rejectUnknownRID', 'master.callCollisionTimeout', 'master.privateCallRouting', 'master.subscriberOp'), '', ''),
        ('Identity', ('daemon', 'iAgree', 'system.identity', 'master.peerId'), '', ''),
    ],
    'host': [
        ('Radio board', ('system.modem.',), 'channel', 'Channel and Calibrate'),
        ('Lists and files', ('system.radio_id.', 'system.radio_alias.', 'system.talkgroup_id.', 'system.iden_table.', 'network.updateLookups', 'network.saveLookups'), 'radios', 'Radios and Talkgroups'),
        ('Logging', ('log.', 'network.packetDump', 'network.debug', 'network.rpcDebug', 'network.restDebug', 'network.allow'), '', ''),
        ('Link to the FNE', ('network.',), '', ''),
        ('P25', ('protocols.p25.',), '', ''),
        ('DMR', ('protocols.dmr.',), '', ''),
        ('NXDN', ('protocols.nxdn.',), '', ''),
        ('Site and channel', ('system.config.', 'system.duplex', 'system.simplexSameFrequency', 'system.timeout', 'system.modeHang', 'system.fixedMode', 'system.rfTalkgroupHang', 'system.activeTickDelay', 'system.idleTickDelay', 'system.localTimeOffset', 'system.disableWatchdogOverflow'), '', ''),
        ('Identity', ('daemon', 'iAgree', 'system.identity', 'system.info.', 'system.cwId.'), '', ''),
    ],
    'bridge': [
        ('Talkgroup and keys', ('network.destinationId', 'network.sourceId', 'network.slot', 'system.txMode', 'system.tek.', 'network.overrideSourceId', 'network.resetCallForSourceIdChange'), 'audio', 'Bridges and patches'),
        ('Audio', ('system.localAudio', 'system.udp', 'system.rxAudioGain', 'system.txAudioGain', 'system.vox', 'system.dropTimeMs', 'system.preambleLeader', 'system.audioDevice', 'system.mdc', 'system.grantDemand', 'system.detectAnalogMDC1200', 'system.dumpSample'), 'audio', 'Bridges and patches'),
        ('Link to the FNE', ('network.',), '', ''),
        ('Logging', ('log.',), '', ''),
        ('Identity', ('daemon', 'iAgree', 'system.identity'), '', ''),
    ],
    'patch': [
        ('Talkgroups and keys', ('network.sourceTGID', 'network.destinationTGID', 'network.sourceSlot', 'network.destinationSlot', 'network.twoWay', 'network.srcTek.', 'network.dstTek.', 'system.digiMode'), 'audio', 'Bridges and patches'),
        ('MMDVM gateways', ('system.mmdvm', 'network.mmdvm'), 'audio', 'Bridges and patches'),
        ('Link to the FNE', ('network.',), '', ''),
        ('Logging', ('log.',), '', ''),
        ('Identity', ('daemon', 'iAgree', 'system.identity'), '', ''),
    ],
}
TRUNK_PATHS = ('protocols.p25.control.', 'protocols.dmr.control.', 'protocols.nxdn.control.', 'master.restrictGrantToAffiliatedOnly', 'master.disallowAdjStsBcast', 'master.disallowExtAdjStsBcast', 'master.adj_site_map.')


def humanize(leaf):
    words = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', leaf.replace('_', ' ')).split()
    out = [w.upper() if w.lower() in ACRONYMS else w.lower() for w in words]
    return (out[0][0].upper() + out[0][1:] if out else leaf) + (' ' + ' '.join(out[1:]) if len(out) > 1 else '')


class Fleet:
    # ---- what kind of system this is --------------------------------------
    def trunking(self):
        t = self.read_conf('host') if 'host' in self.roles() else ''
        return bool(t and any(yamlform.get(t, 'protocols.%s.control.enable' % p) for p in ('p25', 'dmr', 'nxdn')))

    def site_id(self):
        t = self.read_conf('host') if 'host' in self.roles() else ''
        return int(yamlform.get(t, 'network.id') or 0) if t else 0

    def sites(self):
        """Every site this FNE knows: connected now, listed under Who may connect, or this machine's own."""
        out, seen = [], set()

        def add(pid, name, connected, here=False):
            if pid and pid not in seen:
                seen.add(pid); out.append(dict(id=pid, name=name or str(pid), connected=connected, here=here))
        mine = self.site_id()
        for p in (self.live().get('peers') or []):
            add(int(p.get('peerId') or 0), (p.get('config') or {}).get('identity'), bool(p.get('connected')), int(p.get('peerId') or 0) == mine)
        if 'fne' in self.roles():
            for c in self._peer_rows()[1]:
                if c[0].isdigit():
                    add(int(c[0]), c[3], False, int(c[0]) == mine)
        if mine:
            add(mine, self.settings.get('name'), False, True)
        ours = {int(i['peer']): i for i in self.instances.rows()}        # bridges, patches and console channels on this machine
        for s in out:
            if s['id'] in ours:
                s['name'], s['here'], s['kind'] = ours[s['id']]['name'], True, ours[s['id']]['kind']
        return sorted(out, key=lambda s: (not s['here'], not s['connected'], s['id']))

    # ---- many at once -----------------------------------------------------
    def radio_bulk(self, d):
        rids = sorted({_int(r, 1, 9999999, 'Radio ID') for r in d.get('rids') or []})
        if not rids:
            raise UserError('Pick at least one radio.')
        action, out = d.get('action'), {}
        if action in ('delete', 'retire'):
            for rid in rids:
                (self.radio_delete if action == 'delete' else self.radio_retire)(rid)
            return dict(done=len(rids))
        if action in COMMANDS:
            for rid in rids:
                try:
                    self.radio_command(dict(command=action, rid=rid)); out[rid] = 'sent'
                except (UserError, RestError) as e:
                    out[rid] = str(e)
            return dict(results=out)
        if action == 'queue':
            for rid in rids:
                self.queue_rekey(rid, d.get('why') or 'Asked for on the Radios page')
            return dict(done=len(rids))
        if action == 'unqueue':
            for rid in rids:
                self.cancel_rekey(rid)
            return dict(done=len(rids))
        s = d.get('set') or {}
        if not s:
            raise UserError('Nothing to change.')
        with self.lock:
            head, rows = self._rid_rows()
            want = {str(r) for r in rids}
            for c in rows:
                if c[0] not in want:
                    continue
                for k, i in (('enabled', 1), ('canRequestKeys', 4), ('canRekey', 5)):
                    if k in s:
                        c[i] = '1' if s[k] else '0'
                if 'kids' in s:
                    have = [x for x in c[6].split('|') if x]
                    new = ['%04X' % _int(k, 1, 65535, 'Key ID') for k in s['kids'] or []]
                    mode = s.get('kidsMode', 'only')
                    c[6] = '|'.join(new if mode == 'only' else [x for x in have if x not in new] if mode == 'remove' else have + [x for x in new if x not in have])
            self._save_rids(head, rows)
        return dict(done=len(rids))

    def tg_bulk(self, d):
        picks = [(int(t['tgid']), int(t.get('slot') or 1)) for t in d.get('tgs') or []]
        if not picks:
            raise UserError('Pick at least one talkgroup.')
        if d.get('action') == 'delete':
            for tgid, slot in picks:
                self.tg_delete(dict(tgid=tgid, slot=slot))
            return dict(done=len(picks))
        s = d.get('set') or {}
        if not s:
            raise UserError('Nothing to change.')
        tgs = {(t['source']['tgid'], t['source']['slot']): t for t in self.talkgroups()}
        for key in picks:
            t = tgs.get(key)
            if not t:
                continue
            body = dict(tgid=key[0], slot=key[1], name=t['name'], alias=t.get('alias', ''), active=t['config'].get('active', True), parrot=t['config'].get('parrot'), strapping=t['config'].get('strapping', 0))
            body.update({k: s[k] for k in ('active', 'strapping', 'parrot') if k in s})
            self.tg_save(body)
        return dict(done=len(picks))

    def key_bulk(self, d):
        items = d.get('items') or []
        if not items:
            raise UserError('Pick at least one key.')
        if d.get('action') != 'delete':
            raise UserError('Unknown action.')
        # highest index first, so deleting one does not move the next
        for it in sorted(items, key=lambda x: -int(x['index'])):
            self.key_delete(it['kind'], int(it['index']), it.get('kcv', ''))
        return dict(done=len(items))

    # ---- radio commands -----------------------------------------------------
    def radio_command(self, d):
        cmd = d.get('command')
        if cmd not in COMMANDS:
            raise UserError('Unknown radio command.')
        rid = _int(d.get('rid'), 1, 9999999, 'Radio ID')
        heard = self.events.radios.get(rid, {})
        peer = int(d.get('peer') or heard.get('peer') or self.site_id() or 0)
        self.connect()
        if cmd == 'rekey':
            if not self.has_ekc():
                raise UserError('Add DVM-EKC first. Rekeying needs it.')
            r = self.fne.put('/p25/kmf/rekey', dict(dstId=rid, peerId=peer))
            self.events.note_command(rid, 'rekey', time.time())
            return r
        body = dict(command=REST_NAMES.get(cmd, cmd), dstId=rid)
        if cmd == 'monitor':
            # how long the radio keys up: 1 to 3, in units of 10 seconds
            body['txMult'] = _int(d.get('txMult', 1), 1, 3, 'Monitor length')
        if peer:
            body['peerId'] = peer
        if 'fne' in self.roles():
            r = self.fne.put('/p25/rid', body)
        elif 'host' in self.roles():
            r = self.host.put('/p25/rid', {k: v for k, v in body.items() if k != 'peerId'})
        else:
            raise UserError('This machine runs neither DVM-FNE nor DVM-Host.')
        self.events.note_command(rid, cmd, time.time())
        return r

    def command_results(self):
        """What the FNE recorded about recent radio commands."""
        if 'fne' not in self.roles():
            return []
        try:
            self.connect()
            return self.fne.get('/rid/operation/last/30').get('operations', [])
        except RestError:
            return []

    # ---- rekeys that wait for the radio --------------------------------------
    def pending(self):
        return self.settings.setdefault('retry', {})

    def queue_rekey(self, rid, why):
        with self.lock:
            p = self.pending().setdefault(str(rid), dict(since=time.time(), tries=0, last=0))
            p['why'] = why
            if p.pop('gaveUp', None):
                # asked again after the tries ran out: start counting over
                p.update(tries=0, last=0); p.pop('error', None)
            self.save_settings()

    def cancel_rekey(self, rid):
        with self.lock:
            if self.pending().pop(str(rid), None) is not None:
                self.save_settings()

    def retry_view(self):
        return {int(k): v for k, v in self.pending().items()}

    def _on_event(self, kind, d):
        """Called by Events for each new thing in the logs."""
        try:
            if kind == 'call' and d.get('event') == 'end':
                self._heard(d['radio'], d.get('site'))
            elif kind in ('data', 'command'):
                self._heard(d['radio'], d.get('site'))
            elif kind == 'rekey':
                rid, step, state = d['radio'], d['step'], d['state']
                if step in ('key', 'change') and state == 'ok':
                    self.cancel_rekey(rid)
                elif step == 'decrypt':
                    self.queue_rekey(rid, 'The radio said it could not decrypt')
                elif state == 'fail' and step in ('resend', 'ask', 'timeout', 'warm', 'send', 'ack', 'auth', 'change', 'tempkey'):
                    self.queue_rekey(rid, 'The last rekey did not finish')
        except Exception:
            traceback.print_exc()

    def retry_gap(self):
        return 60 * int(self.settings.get('retryMinutes', 10) or 10)

    def _heard(self, rid, peer):
        p = self.pending().get(str(rid))
        if not p or not self.has_ekc():
            return
        now = time.time()
        if now - p.get('last', 0) < self.retry_gap() or self._rekeying(rid, now):
            return
        p.update(last=now, tries=p.get('tries', 0) + 1)
        self.save_settings()
        # the call has just ended; give the radio a moment to drop back to receive
        threading.Timer(2.0, self._fire_rekey, args=(rid, peer)).start()

    def _rekeying(self, rid, now):
        """A rekey for this radio is under way right now."""
        s = next((x for x in reversed(self.events.sessions) if x.rid == rid), None)
        return bool(s) and s.result(now) == 'wait' and now - s.updated < 90

    def keep_trying(self):
        """Once a minute: a queued radio is tried again on the timer, not only when it is heard, until it
        takes its keys, the tries run out, or somebody stops waiting."""
        if not self.has_ekc():
            return
        now, limit = time.time(), int(self.settings.get('retryMax', 48) or 48)
        for rid, p in list(self.pending().items()):
            if p.get('tries', 0) >= limit:
                if not p.get('gaveUp'):
                    p['gaveUp'] = now; p['error'] = 'Tried %d times. Stopped; press Rekey now to go on.' % p['tries']; self.save_settings()
                continue
            if now - p.get('last', 0) < self.retry_gap() or self._rekeying(int(rid), now):
                continue
            heard = self.events.radios.get(int(rid), {})
            p.update(last=now, tries=p.get('tries', 0) + 1); self.save_settings()
            self._fire_rekey(int(rid), heard.get('peer'))

    def _fire_rekey(self, rid, peer):
        try:
            self.radio_command(dict(command='rekey', rid=rid, peer=peer))
        except Exception as e:
            with self.lock:
                p = self.pending().get(str(rid))
                if p:
                    p['error'] = str(e); self.save_settings()

    # ---- the shape of the settings page -------------------------------------
    def settings_meta(self, which, items):
        """Add a category, a plain title and a pointer to the page that manages it, to each setting."""
        cats, trunk = CATS.get(which, []), self.trunking()
        for i in items:
            path = i['path']
            cat = next((c for c in cats if any(path == p or path.startswith(p) for p in c[1])), None)
            i['cat'] = cat[0] if cat else (humanize(path.split('.')[0]) if '.' in path else 'General')
            i['title'] = humanize(path.split('.')[-1])
            i['managed'], i['managedBy'] = (cat[2], cat[3]) if cat and cat[2] else ('', '')
            i['trunk'] = not trunk and any(path.startswith(p) for p in TRUNK_PATHS)
        return items

    def controls_catalog(self):
        trunk = self.trunking()
        out = control.catalog(self.roles())
        for c in out:
            c['trunkOnly'] = c['flag'] == 'trunk' and not trunk
        return dict(commands=out, trunking=trunk)
