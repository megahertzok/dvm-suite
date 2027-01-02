"""Turns dvmfne and dvmhost log lines into things a person can troubleshoot with:
rekey attempts, radio activity, signal quality and recent faults.

Every pattern here is written against the log calls in dvmhost a5ccc51.
"""
import collections, datetime, glob, os, re, threading, time
from .base import both

HEAD = re.compile(r'^([DIWEF]): (\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d\.\d+)\s+(?:\((\w+)\))?\s*(.*)$')
# DVM can lose the time from every later line (a race while it copies a site's log), so these must still count
BARE = re.compile(r'^([DMIWEF]): \((\w+)\)\s?(.*)$')
KMM = 'KMM (Key Management Message)'

# (pattern, step id, state, title, what to do). First match wins.
OTAR = [
    (r'CONV_DATA_REG|registration ACCEPT, llId = (?P<rid>\d+)', 'register', 'ok', 'Radio registered for data', ''),
    (r'registration DENY, llId = (?P<rid>\d+), reason = \d+ \((?P<why>.*?)\)', 'register', 'fail', 'Data registration refused: {why}',
     'Check that this radio is in the Radios list and enabled, and that its IP setting matches.'),
    (r'rekey denied; RID (?P<rid>\d+) has no key policy entry', 'allowed', 'fail', 'Radio is not in the radio list',
     'Add this radio ID under Radios and turn on "Can rekey".'),
    (r'rekey denied; RID (?P<rid>\d+) disabled', 'allowed', 'fail', 'Radio is disabled', 'Enable it under Radios.'),
    (r'rekey denied; RID (?P<rid>\d+) not rekeyable', 'allowed', 'fail', 'Radio is not allowed to rekey', 'Turn on "Can rekey" for it under Radios.'),
    (r'no UKEK found for rekey request, llId = (?P<rid>\d+)', 'ukek', 'fail', 'KMF has no UKEK for this radio',
     'Add a UKEK for this radio ID under Keys, then load the same key into the radio with your keyloader.'),
    (r'HELLO \(Hello\), llId = (?P<rid>\d+), flag = \$02', 'request', 'fail', 'Radio asked, but says it has no UKEK',
     'The UKEK is not in the radio any more, or never was. Open Radios, Manage, Show load sheet, and load it again with your keyloader. Then turn on Infinite UKEK Retention in CPS, under Secure Wide, or a battery change can erase it again.'),
    (r'HELLO \(Hello\), llId = (?P<rid>\d+), flag = \$\w+ \((?P<why>.*?)\), auth = (?P<auth>\d)', 'request', 'ok', 'Radio asked for a rekey', ''),
    (r'KMF-initiated rekey, RSI = (?P<rid>\d+)', 'request', 'ok', 'The KMF asked the radio to rekey', ''),
    (r'UNABLE_TO_DECRYPT.*llId = (?P<rid>\d+)', 'decrypt', 'fail', 'Radio says it cannot decrypt',
     'Its keys are stale or missing. A rekey is queued for the next time it is heard, or request one from the radio now.'),
    (r'WARM_START_CMD .*RSI = (?P<rid>\d+), temporaryKId = \$(?P<kid>\w+), again, attempt = (?P<why>\d+/\d+)', 'warm', 'wait', 'No answer. Warm start sent again ({why}), waiting on the radio', ''),
    (r'WARM_START_CMD .*RSI = (?P<rid>\d+), temporaryKId = \$(?P<kid>\w+)\b(?!, again)', 'warm', 'wait', 'Warm start sent, waiting on the radio', ''),
    (r'REKEY_ACK .*llId = (?P<rid>\d+), ackMessageId = \$20', 'warm', 'ok', 'Radio answered the warm start', ''),
    (r'REKEY_ACK .*llId = (?P<rid>\d+), ackMessageId = \$1E', 'ack', 'ok', 'Radio answered the rekey', ''),
    (r'REKEY_ACK .*llId = (?P<rid>\d+), algId = \$\w+, kId = \$(?P<kid>\w+), status = \$00', 'key', 'ok', 'Key {kid} accepted', ''),
    (r'REKEY_ACK .*llId = (?P<rid>\d+), algId = \$\w+, kId = \$(?P<kid>\w+), status = \$\w+ \((?P<why>.*?)\)\s*$', 'key', 'fail', 'Key {kid} rejected: {why}',
     'If it says failed to decrypt, the UKEK is right but the DVM build is old. Open Updates and build it.'),
    (r'REKEY_CMD \(Rekey Command\), llId = \d+, kId = \$(?P<kid>\w+), RSI = (?P<rid>\d+), batch = \d+/\d+, keyCount = (?P<n>\d+), moreToFollow = \d, again, attempt = (?P<why>\d+/\d+)', 'send', 'wait',
     'No confirmation. Sent {n} key(s) again ({why}), waiting on the radio', ''),
    (r'(?!.*, again)REKEY_CMD \(Rekey Command\), llId = \d+, kId = \$(?P<kid>\w+), RSI = (?P<rid>\d+), batch = (?P<why>\d+/\d+), keyCount = (?P<n>\d+)', 'send', 'wait',
     'Sent {n} key(s), waiting on the radio', ''),
    (r'CHANGEOVER_CMD.*RSI = (?P<rid>\d+)', 'change', 'wait', 'Told the radio to switch to the new keys', ''),
    (r'CHANGEOVER_RSP.*llId = (?P<rid>\d+)', 'change', 'ok', 'Radio switched to the new keys', ''),
    (r'NULL_CMD \(Null Command\), update complete.*RSI = (?P<rid>\d+)', 'done', 'ok', 'Told the radio the update is over', ''),
    (r'Warm-Start acknowledgment timed out; sending it again, RSI = (?P<rid>\d+), attempt = (?P<why>\d+/\d+)', 'warm', 'wait', 'No answer. Warm start sent again ({why}), waiting on the radio', ''),
    (r'Rekey acknowledgment timed out; sending the Rekey Command again, RSI = (?P<rid>\d+), attempt = (?P<why>\d+/\d+)', 'send', 'wait', 'No confirmation. Sent the keys again ({why}), waiting on the radio', ''),
    (r'Warm-Start acknowledgment timed out; beginning Rekey, RSI = (?P<rid>\d+)', 'warm', 'fail', 'No answer to the warm start',
     'The radio may not be hearing the hotspot. Check signal and tuning, and check the UKEK matches.'),
    (r'rekey transaction timed out, RSI = (?P<rid>\d+)', 'ack', 'fail', 'No confirmation from the radio',
     'Check signal and tuning, then try again. If the temporary key was accepted, the UKEK is right. A radio that took every block and said nothing '
     'dropped the message as a replay: DVM programs before build 10 count from 3 again after an FNE restart. Leave Warm start on until the update.'),
    (r'no common AES TEK available for MAC, RSI = (?P<rid>\d+)', 'send', 'fail', 'No AES-256 voice key to send',
     'Add at least one AES-256 voice key under Keys, and check the radio\'s allowed key list.'),
    (r'aborting rekey, no KEK.*RSI = (?P<rid>\d+)', 'ukek', 'fail', 'No key to protect the rekey with', 'Add a UKEK for this radio under Keys.'),
    (r'aborting rekey, no keys to keyload.*RSI = (?P<rid>\d+)', 'send', 'fail', 'No keys this radio is allowed to have',
     'Check the allowed key list for the radio.'),
    (r'aborting rekey, RID (?P<rid>\d+) has no key policy entry', 'allowed', 'fail', 'Radio is not in the radio list', 'Add it under Radios.'),
    (r'invalid source/destination RSI, llId = (?P<rid>\d+).*kmfRSI = (?P<why>\d+)', 'request', 'fail', 'Radio is calling a different KMF ID',
     'Set the KMF ID in the radio to {why}, or change the KMF ID under Network.'),
    (r'(?P<why>invalid MAC|unsupported MAC type/algorithm|MAC TEK not found|MAC required for message type/MN|invalid/replayed message number), RSI = (?P<rid>\d+)',
     'auth', 'fail', 'Message failed its security check: {why}', 'A shared voice key does not match between the radio and the KMF. Reload the keys by keyloader once.'),
    (r'KMM NACK, RSI = (?P<rid>\d+).*?status = \$\w+ \((?P<why>.*?)\)', 'ack', 'fail', 'Radio refused: {why}', 'Compare the UKEK check values, then try again.'),
    (r'NAK \(Negative Acknowledge\), llId = (?P<rid>\d+).*?status = \$\w+ \((?P<why>.*?)\)', 'ack', 'fail', 'Radio refused: {why}', 'Compare the UKEK check values, then try again.'),
    (r'UNABLE_TO_DECRYPT.*llId = (?P<rid>\d+)', 'ack', 'fail', 'Radio could not decrypt the message', 'The radio is missing a key the KMF used. Compare check values.'),
    (r'rejecting unregistered DLI RSI = (?P<rid>\d+)', 'register', 'fail', 'Radio asked over IP before registering',
     'The radio should register with the KMF first. Check the KMF IP address and port in its OTAR profile.'),
    (r'Response Kind 1 request, no OTAR response sent, llId = (?P<rid>\d+)', 'request', 'fail', 'Radio did not ask for an answer',
     'DVM stays quiet when a request says no reply is wanted. Check the OTAR profile in the codeplug.'),
    (r'SCEP uplink unauthorized, llId = (?P<rid>\d+), srcIp = (?P<why>[\d.]+)', 'register', 'fail', 'Radio used an IP address it was not given: {why}',
     'Make the IP address in the radio match the one under Radios.'),
    (r'rekey request denied, llId = (?P<rid>\d+)', 'allowed', 'fail', 'KMF turned the request down', 'Look at the lines just above this one in the log.'),
]
OTAR = [(re.compile(p), a, b, c, d) for p, a, b, c, d in OTAR]

# what dvmhost says about lost blocks. These come from the radio side, so they only join a rekey already under way.
LOST = [
    (r'OSP, resending (?:all (?P<all>\d+) blocks|blocks (?P<some>[\d ]+) of (?P<of>\d+)), llId = (?P<rid>\d+), attempt = (?P<n>\d+)', 'resend', 'wait'),
    (r'OSP ACK RETRY, llId = (?P<rid>\d+), exceeded retries', 'resend', 'fail'),
    (r'OSP, no answer from (?P<rid>\d+) in (?P<secs>\d+) s, resending all (?P<all>\d+) blocks, attempt = (?P<n>\d+)', 'resend', 'wait'),
    (r'OSP, no answer from (?P<rid>\d+) after (?P<n>\d+) sends, giving up', 'resend', 'fail'),
    (r'asking for blocks (?P<some>[\d ]+) of (?P<of>\d+) again, llId = (?P<rid>\d+)', 'ask', 'wait'),
    (r'got blocks (?P<some>[\d ]+|\(none\)) again, llId = (?P<rid>\d+)', 'ask', 'ok'),
]
LOST = [(re.compile(p), a, b) for p, a, b in LOST]

HEX = re.compile(r'^\s*[0-9A-Fa-f]{4}:\s+(?:[0-9A-Fa-f]{2}\s+)+')
UNKNOWN = re.compile(r'\bunknown\b|\bunhandled\b', re.I)
BORING = re.compile(r'CPU type|location unknown|encode', re.I)

CALL = re.compile(r'P25, (?:Private )?Call (Start|End), peer = (\d+).*?srcId = (\d+), dstId = (\d+)(?:, duration = (\d+))?.*?streamId = (\d+)')
VOICE_RF = re.compile(r'P25 Voice Call, srcId = (\d+), dstId = (\d+)')
HDU = re.compile(r'HDU \(Header Data Unit\), dstId = (\d+), algo = \$(\w+), kid = \$(\w+)')
BER = re.compile(r'TDU \(.*?\), total frames: (\d+).*BER: ([\d.]+)%')
DATACALL = re.compile(r'PDU \(Packet Data Unit\), (CONV_DATA_REG|KMM|ISP|ARP)')
DATAPEER = re.compile(r'P25, Data Call (Start|End), peer = (\d+), (?:llId|srcId) = (\d+)')
# radio commands and their answers, as dvmhost and the FNE log them
# what dvmhost logs when a radio answers over the air: op $80 check, $FF inhibit, $FE uninhibit
TSDU_RF = re.compile(r'P25, TSDU .*?(IOSP_EXT_FNCT|IOSP_ACK_RSP|ISP_STS_Q_RSP|IOSP_STS_UPDT|IOSP_MSG_UPDT) \(.*?\)(?:, op = \$(\w+))?.*?(?:tgt|srcId) = (\d+)')
EMERG = re.compile(r'P25, LDU1.*?srcId = (\d+), dstId = (\d+).*?emerg = 1')       # dvmhost's voice line with the emergency bit set
# the orange button: an Emergency Alarm Request on the air, and the radio clearing it. dvmhost answers both with an acknowledgment.
EMERG_TSDU = re.compile(r'P25, TSDU .*?ISP_EMERG_ALRM_REQ \(Emergency Alarm Request\).*?srcId = (\d+), dstId = (\d+)')
EMERG_CANCEL = re.compile(r'P25, TSDU .*?ISP_CAN_SRV_REQ \(Cancel Service Request\), AIV = \d, serviceType = \$27, reason = \$00, srcId = (\d+)')
# a line the FNE keeps for one of its sites: "U: 000100001 (  BP-LAB) I: 2027-01-02T11:13:58.053 (RF) P25, TSDU ..."
RELAY = re.compile(r'^U: (\d+) \(\s*([^)]*)\) ([DIWEF]): (\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d\.\d+)\s+(?:\((\w+)\))?\s*(.*)$')
OPS = {'80': 'radio check', 'FF': 'radio inhibit', 'FE': 'radio uninhibit', 'IOSP_ACK_RSP': 'call alert', 'ISP_STS_Q_RSP': 'status query', 'IOSP_STS_UPDT': 'status update', 'IOSP_MSG_UPDT': 'message'}
COMMAND = re.compile(r'(radio check|radio inhibit|radio uninhibit|call alert|status query|radio monitor|radio dynamic regroup(?: cancel)?) (request|response) from (\d+) to (?:TG)?(\d+)|(ack response) from (\d+) to (\d+)|(status query response|status update) from (\d+)')


WEAK = 'The radio and the board hear each other, but not cleanly. Move the radio to 10 to 20 feet with both antennas on, then try again. If it keeps happening, calibrate the board.'


class Session:
    def __init__(self, rid, at):
        self.rid, self.started, self.updated, self.steps, self.raw = rid, at, at, [], []

    def step(self, sid, state, title, fix, at):
        self.updated = at
        for s in self.steps:
            if s['id'] == sid and s['state'] == 'wait' and sid != 'key':
                s.update(state=state, title=title, fix=fix, at=at)
                return
        self.steps.append(dict(id=sid, state=state, title=title, fix=fix, at=at))

    def result(self, now):
        st = self.steps
        if any(s['state'] == 'fail' for s in st):
            bad = [s for s in st if s['state'] == 'fail'][-1]
            later = st[st.index(bad) + 1:]
            if not (later and any(s['id'] == 'ack' and s['state'] == 'ok' for s in later)):
                return 'fail'
        acked = any(s['id'] == 'ack' and s['state'] == 'ok' for s in st)
        if acked and any(s['id'] == 'key' and s['state'] == 'ok' for s in st):
            return 'ok'
        if now - self.updated > 45:
            return 'stalled'
        return 'wait'

    def view(self, now):
        return dict(rid=self.rid, started=self.started, updated=self.updated, steps=self.steps,
                    result=self.result(now), raw=self.raw[-60:])


class Events:
    def __init__(self):
        self.lock = threading.RLock()
        self.lines = {w: collections.deque(maxlen=4000) for w in ('fne', 'host', 'bridge', 'patch')}
        self.at = {}
        self.seq = 0
        self.sessions, self.calls = collections.deque(maxlen=60), collections.deque(maxlen=100)
        self.radios, self.quality = {}, collections.deque(maxlen=60)
        self.last = {}       # named moments, e.g. last RF activity
        self.current = None  # stream in progress on RF
        self.subs, self.born = [], time.time() - 5
        self.unknown, self.unknown_file, self._dump = collections.deque(maxlen=500), None, None
        self.commands = collections.deque(maxlen=200)   # radio commands sent, and what came back

    def note_command(self, rid, cmd, at):
        with self.lock:
            self.commands.append(dict(at=at, radio=rid, what=cmd, dir='sent'))

    def _command(self, at, text, src, tag=''):
        if tag == 'RF':
            m = TSDU_RF.search(text)
            if m:
                lco, op, radio = m.groups()
                what = OPS.get((op or '').upper()) if lco == 'IOSP_EXT_FNCT' else OPS.get(lco)
                if what and int(radio) > 0:
                    self._answer(at, int(radio), what)
                return True
        m = COMMAND.search(text)
        if not m:
            return False
        g = m.groups()
        if g[0]:
            what, d, a, b = g[0], g[1], int(g[2]), int(g[3])
            radio = b if d == 'request' else a
        elif g[4]:
            what, d, radio = 'call alert', 'response', int(g[5])
        else:
            what, d, radio = g[7], 'response', int(g[8])
        if d == 'response' and radio > 0:
            self._answer(at, radio, what)
        return True

    def _answer(self, at, radio, what):
        self.commands.append(dict(at=at, radio=radio, what=what, dir='answer'))
        self.radios.setdefault(radio, {}).update(last=at, what='answer')
        self.emit('command', at, dict(at=at, radio=radio, what=what))

    def emit(self, kind, at, d):
        """Pass news on, but not the old log lines read at start-up."""
        if at and at >= self.born:
            for f in self.subs:
                f(kind, d)

    def _unidentified(self, src, at, tag, text):
        """Keep anything DVM could not name, with the bytes it printed after it."""
        if HEX.match(text):
            if self._dump and self._dump['src'] == src and at - self._dump['at'] < 1:
                self._dump['raw'].append(text.strip())
        elif UNKNOWN.search(text) and not BORING.search(text):
            self._dump = d = dict(src=src, at=at, tag=tag, text=text, raw=[])
            self.unknown.append(d)
            self.emit('unidentified', at, dict(at=at, src=src, text=text))
            if self.unknown_file and at >= self.born:
                with open(self.unknown_file, 'a') as f:
                    f.write(datetime.datetime.fromtimestamp(at).isoformat() + ' ' + src + ' ' + text + '\n')

    @staticmethod
    def stamp(d, t):
        # DVM writes local time
        return datetime.datetime.strptime(d + ' ' + t[:12], '%Y-%m-%d %H:%M:%S.%f').timestamp()

    def feed(self, src, line, live=True):
        m, bare = HEAD.match(line), None
        if not m:
            bare = BARE.match(line)
        with self.lock:
            self.seq += 1
            if not m and not bare:
                r = RELAY.match(line) if src == 'fne' else None
                if r:
                    # another site's log, kept by the FNE: an emergency there matters here too
                    peer, site, lvl, d, t, tag, text = r.groups()
                    at = self.stamp(d, t)
                    self.lines[src].append(dict(n=self.seq, lvl=lvl, at=at, tag=tag or '', text='%s: %s' % (site.strip() or peer, text), site=int(peer)))
                    self._emergencies(at, tag or '', text, int(peer))
                    return
                self.lines[src].append(dict(n=self.seq, lvl='', at=None, tag='', text=line))
                return
            if m:
                lvl, d, t, tag, text = m.groups()
                at = self.stamp(d, t)
                self.at[src] = at
            else:
                lvl, tag, text = bare.groups()
                at = time.time() if live else self.at.get(src) or time.time()
            self.lines[src].append(dict(n=self.seq, lvl=lvl, at=at, tag=tag or '', text=text))
            self.emit('line', at, dict(src=src, lvl=lvl, at=at, tag=tag or '', text=text))
            self._unidentified(src, at, tag or '', text)
            if src in ('fne', 'host'):
                (self._fne if src == 'fne' else self._host)(at, lvl, tag or '', text)

    def _session(self, rid, at, new=False):
        for s in reversed(self.sessions):
            if s.rid == rid:
                if not new and at - s.updated < 120:
                    return s
                break
        s = Session(rid, at)
        self.sessions.append(s)
        return s

    def _fne(self, at, lvl, tag, text):
        m = CALL.search(text)
        if m:
            kind, peer, src, dst, dur, stream = m.groups()
            if kind == 'Start':
                self.calls.append(dict(stream=stream, at=at, src=int(src), dst=int(dst), peer=int(peer), dur=None, live=True))
                self.emit('call', at, dict(event='start', at=at, radio=int(src), talkgroup=int(dst), site=int(peer)))
            else:
                for c in reversed(self.calls):
                    if c['stream'] == stream:
                        c.update(live=False, dur=int(dur or 0))
                        self.emit('call', at, dict(event='end', at=at, radio=int(src), talkgroup=int(dst), site=int(peer), seconds=int(dur or 0)))
                        break
            self.radios.setdefault(int(src), {}).update(last=at, what='voice', peer=int(peer))
            return
        m = DATAPEER.search(text)
        if m and m.group(1) == 'End':
            rid = int(m.group(3))
            self.radios.setdefault(rid, {}).update(last=at, what='data', peer=int(m.group(2)))
            self.emit('data', at, dict(at=at, radio=rid, site=int(m.group(2))))
        if self._command(at, text, 'fne'):
            return
        if 'Loaded' in text and 'crypto lookup table' in text:
            self.last['keys_loaded'] = at
            self.last.pop('keys_error', None)
        elif 'EKC' in text and lvl == 'E' or 'crypto container' in text and lvl == 'E':
            self.last['keys_error'] = text
        if KMM not in text and 'PDU (Packet Data Unit)' not in text:
            return
        for rx, sid, state, title, fix in OTAR:
            m = rx.search(text)
            if not m:
                continue
            g = m.groupdict()
            if not g.get('rid'):
                return
            rid = int(g['rid'])
            if sid == 'register' and state == 'ok':
                self.radios.setdefault(rid, {}).update(last=at, what='data', registered=at)
                return
            fmt = {k: v or '' for k, v in g.items()}
            if re.fullmatch(r'[0-9A-Fa-f]{1,4}', fmt.get('kid', '')):
                fmt['kid'] = both(int(fmt['kid'], 16), 4)     # the log has it in hex
            plain = re.match(r'^[A-Z_]+ \((.+?)\)?$', fmt.get('why', ''))
            if plain:
                fmt['why'] = plain.group(1).lower()
            # a repeated Hello inside one exchange is the radio retrying
            s = self._session(rid, at)
            if sid == 'request' and any(x['id'] != 'request' for x in s.steps):
                s = self._session(rid, at, new=True)
            if sid == 'allowed' and s.steps and s.steps[-1]['id'] == 'request' and s.steps[-1]['state'] == 'fail':
                s.raw.append(text)
                return                                    # refused because the radio has no UKEK, already said
            if sid == 'key' and not any(x['id'] == 'ack' for x in s.steps):
                # the warm start answer carries a status for its throwaway key
                sid, title = 'tempkey', 'Temporary key accepted' if state == 'ok' else 'Radio rejected it: {why}'
                fix = fix and 'The UKEK in the radio is not the one under Keys. Show the load sheet and load it again.'
            s.step(sid, state, title.format(**fmt), fix.format(**fmt), at)
            if 'timed out' in text and any(x['id'] in ('resend', 'ask') for x in s.steps):
                # it did answer. Say what really happened.
                s.steps[-1].update(title='Ran out of time while blocks were being lost', fix=WEAK)
                title = s.steps[-1]['title']
            self.emit('rekey', at, dict(at=at, radio=rid, step=sid, state=state, text=title.format(**fmt)))
            s.raw.append(text)
            self.radios.setdefault(rid, {}).update(last=at, what='rekey')
            return

    def _lost(self, at, text):
        for rx, sid, state in LOST:
            m = rx.search(text)
            if not m:
                continue
            rid, g = int(m.group('rid')), m.groupdict()
            s = next((x for x in reversed(self.sessions) if x.rid == rid and at - x.updated < 60), None)
            if not s or any(x['id'] == 'key' for x in s.steps):
                return
            some = (g.get('some') or '').split()
            if sid == 'resend' and state == 'wait' and g.get('secs'):
                title = 'Radio said nothing for %s s. Sent the whole message again, try %s' % (g['secs'], g['n'])
            elif sid == 'resend' and state == 'wait':
                title = ('Radio missed %d of %s blocks. Sent just those again' % (len(some), g['of']) if some else 'Radio missed blocks. Sent all %s again' % g['all']) + ', try ' + g['n']
            elif sid == 'resend' and g.get('n'):
                title = 'Radio said nothing after %s sends. Gave up on this message' % g['n']
            elif sid == 'resend':
                title = 'Radio still missed blocks after the last try'
            else:
                title = 'Got the missing blocks' if state == 'ok' else 'Radio answered, but %d of %s blocks were damaged. Asked for them again' % (len(some), g['of'])
            s.step(sid, state, title, WEAK if state == 'fail' else '', at)
            s.raw.append('dvmhost: ' + text)
            self.emit('rekey', at, dict(at=at, radio=rid, step=sid, state=state, text=title))
            return

    def _emergencies(self, at, tag, text, site=None):
        """Emergencies as dvmhost logs them: the alarm itself (a TSDU heard on the air), a voice call with the
        emergency bit, and the radio clearing its alarm. The FNE echoes an alarm back to every site as a network
        TSDU, so only what arrived over the air counts."""
        if 'TSDU' in text:
            if tag != 'RF':
                return
            m = EMERG_TSDU.search(text)
            if m:
                self.radios.setdefault(int(m[1]), {}).update(last=at, what='emergency')
                self.emit('emergency', at, dict(src=int(m[1]), dst=int(m[2]), at=at, kind='alarm', site=site))
                return
            m = EMERG_CANCEL.search(text)
            if m:
                self.emit('emergency', at, dict(src=int(m[1]), at=at, cancel=True, site=site))
            return
        m = EMERG.search(text)
        if m:
            self.emit('emergency', at, dict(src=int(m[1]), dst=int(m[2]), at=at, kind='voice', site=site))

    def _host(self, at, lvl, tag, text):
        if 'PDU (Packet Data Unit)' in text:
            self._lost(at, text)
        self._emergencies(at, tag, text)
        if lvl in 'EF':
            self.last['host_error'] = (at, text)
        if 'Modem Ready' in text:
            self.last['modem_ready'] = at
            self.last.pop('modem_error', None)
        elif tag == 'MODEM' and lvl in 'EF':
            self.last['modem_error'] = (at, text)
        if tag == 'NET':
            if lvl == 'E' or 'NAK' in text:
                self.last['net_error'] = (at, text)
        if self._command(at, text, 'host', tag):
            return
        m = VOICE_RF.search(text)
        if m:
            self.last['rf'] = at
            self.current = dict(src=int(m.group(1)), dst=int(m.group(2)))
            self.radios.setdefault(int(m.group(1)), {}).update(last=at, what='voice')
            return
        m = HDU.search(text)
        if m and self.current:
            self.current.update(alg=m.group(2), kid=m.group(3))
        m = BER.search(text)
        if m:
            self.last['rf'] = at
            c, self.current = self.current or {}, None
            self.quality.append(dict(at=at, ber=float(m.group(2)), frames=int(m.group(1)), **c))
            return
        if tag == 'RF' and DATACALL.search(text):
            self.last['rf'] = self.last['rf_data'] = at

    # ---- read side -------------------------------------------------------
    def log(self, src, after=0, limit=600):
        with self.lock:
            rows = [r for s in ((src,) if src in self.lines else self.lines) for r in
                    (dict(r, src=s) for r in self.lines[s] if r['n'] > after)]
            rows.sort(key=lambda r: r['n'])
            return rows[-limit:]

    def rekeys(self):
        now = time.time()
        with self.lock:
            return [s.view(now) for s in reversed(self.sessions)]


class Tailer(threading.Thread):
    """Follows the newest DVM log file of one program, across day changes. A program that
    runs several times over (bridges, patches, console channels) writes one file each,
    named PROGRAM-id-date.log, and every one of them is followed."""

    def __init__(self, events, src, pattern):
        super().__init__(daemon=True)
        self.events, self.src, self.pattern = events, src, pattern
        self.files, self.started = {}, False

    def poll(self):
        newest = {}
        for f in glob.glob(self.pattern):
            if 'activity' in f:
                continue
            key = re.sub(r'-\d{4}-\d{2}-\d{2}\.log$', '', os.path.basename(f))
            if key not in newest or os.path.getmtime(f) > os.path.getmtime(newest[key]):
                newest[key] = f
        for key, path in newest.items():
            st = self.files.get(key)
            if not st or st['path'] != path:
                if st and os.path.exists(st['path']):
                    self._read(st)
                st = self.files[key] = dict(path=path, pos=max(0, os.path.getsize(path) - 2_000_000), buf=b'', live=self.started)
                if st['pos']:
                    with open(path, 'rb') as f:
                        f.seek(st['pos']); f.readline(); st['pos'] = f.tell()
            self._read(st)
        self.started = True

    def _read(self, st):
        if os.path.getsize(st['path']) < st['pos']:
            st['pos'] = 0
        with open(st['path'], 'rb') as f:
            f.seek(st['pos'])
            data = f.read()
            st['pos'] = f.tell()
        *lines, st['buf'] = (st['buf'] + data).split(b'\n')
        for ln in lines:
            if ln.strip():
                self.events.feed(self.src, ln.decode('utf-8', 'replace').rstrip(), st['live'])
        st['live'] = True

    def run(self):
        while True:
            try:
                self.poll()
            except OSError:
                pass
            time.sleep(0.5)
