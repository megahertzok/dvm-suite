#!/usr/bin/env python3
"""Rekey tracker test. Lines follow the formats in dvmhost's P25OTARService.cpp."""
import datetime, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dvmm.events import Events
K = 'P25, KMM (Key Management Message), KMM, '


def lines(t0, rows, tag='P25'):
    return ['%s: %s (%s) %s' % (r[1], datetime.datetime.fromtimestamp(t0 + r[0]).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3], r[3] if len(r) > 3 else tag, r[2]) for r in rows]


def good(rid):
    return [(0, 'I', K + 'HELLO (Hello), llId = %d, flag = $01 (REKEY_REQUEST_UKEK), auth = 0, MN = 0' % rid),
            (.3, 'I', K + 'WARM_START_CMD (Warm-Start Command), llId = 9999999, RSI = %d, temporaryKId = $7A31' % rid),
            (1.9, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, ackMessageId = $20, numOfStatus = 1' % rid),
            (1.9, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, algId = $84, kId = $7A31, status = $00 (CMD_PERFORMED (Command Performed))' % rid),
            (2.1, 'I', K + 'REKEY_CMD (Rekey Command), llId = 9999999, kId = $0123, RSI = %d, batch = 1/1, keyCount = 2, moreToFollow = 0' % rid),
            (4.0, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, ackMessageId = $1E, numOfStatus = 2' % rid),
            (4.0, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, algId = $84, kId = $0123, status = $00 (CMD_PERFORMED (Command Performed))' % rid),
            (4.0, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, algId = $84, kId = $0124, status = $00 (CMD_PERFORMED (Command Performed))' % rid),
            (4.2, 'I', K + 'CHANGEOVER_CMD (Changeover Command), llId = 9999999, RSI = %d, supersededKeysetId = $01, activeKeysetId = $01' % rid),
            (5.1, 'I', K + 'CHANGEOVER_RSP (Changeover Response), llId = %d, supersededKeysetId = $01, activeKeysetId = $01' % rid)]


def bad(rid):
    return good(rid)[:3] + [(1.9, 'I', K + 'REKEY_ACK (Rekey Acknowledge), llId = %d, algId = $84, kId = $7A31, status = $06 (FAILED_TO_DECRYPT (Failed to Decrypt))' % rid)]


if __name__ == '__main__':
    def go(rows, back=10):
        e = Events()
        for l in lines(time.time() - back, rows):
            e.feed('fne', l)
        return e.rekeys()
    s = go(good(1234))
    assert len(s) == 1 and s[0]['result'] == 'ok' and [x['id'] for x in s[0]['steps']] == ['request', 'warm', 'tempkey', 'send', 'ack', 'key', 'key', 'change'], s
    s = go(bad(1234)); assert s[0]['result'] == 'fail' and 'UKEK' in s[0]['steps'][-1]['fix'], s
    s = go(good(1)[:2], 100); assert s[0]['result'] == 'stalled', s
    s = go(good(1)[:2], 2); assert s[0]['result'] == 'wait', s
    s = go([good(7)[0], (0, 'I', K + 'HELLO (Hello), no UKEK found for rekey request, llId = 7')]); assert s[0]['result'] == 'fail' and 'UKEK' in s[0]['steps'][-1]['title'], s
    s = go([(0, 'I', K + 'HELLO (Hello), llId = 7, flag = $02 (rekey requested with no UKEK), auth = 0, MN = 0'), (0, 'I', K + 'HELLO (Hello), rekey request denied, llId = 7')])
    assert s[0]['result'] == 'fail' and len(s[0]['steps']) == 1 and 'no UKEK' in s[0]['steps'][0]['title'] and 'load it again' in s[0]['steps'][0]['fix'], s
    s = go([(0, 'I', K + 'HELLO (Hello), rekey denied; RID 7 not rekeyable')]); assert s[0]['rid'] == 7 and s[0]['result'] == 'fail', s
    s = go(good(7) + [(a + 9, b, c) for a, b, c in good(7)], 20); assert [x['result'] for x in s] == ['ok', 'ok'], s
    s = go(good(7)[:2] + [(8, 'W', 'P25, KMM (Key Management Message), Warm-Start acknowledgment timed out; beginning Rekey, RSI = 7')], 20); assert s[0]['result'] == 'fail', s
    print('tracker ok')

# DVM can stop writing the time. A rekey must still be followed.
e = Events()
for x in ('HELLO (Hello), llId = 48207, flag = $01 (rekey requested with UKEK), auth = 0, MN = 0', 'REKEY_ACK (Rekey Acknowledge), llId = 48207, ackMessageId = $1E, numOfStatus = 1',
          'REKEY_ACK (Rekey Acknowledge), llId = 48207, algId = $84, kId = $03E9, status = $06 (FAILED_TO_DECRYPT (Failed to Decrypt))'):
    e.feed('fne', 'I: (P25) P25, KMM (Key Management Message), KMM, ' + x)
t = [s['title'] for s in e.rekeys()[0]['steps']]
assert len(t) == 3 and '1001 dec (03E9 hex)' in t[2] and 'failed to decrypt' in t[2], t
print('lines without a time ok')

# Lost blocks, in the words dvmhost uses, must not be called "no answer".
def lost(rows):
    e, t0 = Events(), time.time() - 20
    for i, (src, x) in enumerate(rows):
        t = time.localtime(t0 + i)
        e.feed(src, time.strftime('I: %Y-%m-%d %H:%M:%S.000 ', t) + ('(P25) ' if src == 'fne' else '(RF) ') + x)
    return e.rekeys()[0]
KM, PD = 'P25, KMM (Key Management Message), ', 'P25, PDU (Packet Data Unit), '
ask = ('fne', KM + 'KMM, HELLO (Hello), llId = 48207, flag = $01 (rekey requested with UKEK), auth = 0, MN = 0')
send = ('fne', KM + 'KMM, REKEY_CMD (Rekey Command), llId = 9999999, kId = $F001, RSI = 48207, batch = 1/1, keyCount = 1, moreToFollow = 0')
s = lost([ask, ('host', PD + 'OSP, response, asking for blocks 0 1 of 3 again, llId = 48207, n = 2'), ('host', PD + 'ISP, got blocks 0 1 again, llId = 48207, n = 2'), send,
          ('host', PD + 'OSP, resending blocks 2 5 6 of 7, llId = 48207, attempt = 1'), ('host', PD + 'OSP, resending blocks 5 of 7, llId = 48207, attempt = 2'),
          ('host', PD + 'ISP, response, OSP ACK RETRY, llId = 48207, exceeded retries, undeliverable'), ('fne', KM + 'rekey transaction timed out, RSI = 48207')])
t = [x['title'] for x in s['steps']]
assert t[1:] == ['Got the missing blocks', 'Sent 1 key(s), waiting on the radio', 'Radio still missed blocks after the last try', 'Ran out of time while blocks were being lost'], t
assert s['result'] == 'fail' and 'UKEK' not in s['steps'][-1]['fix'], s
s = lost([ask, send, ('host', PD + 'OSP, resending blocks 2 5 of 7, llId = 48207, attempt = 1'), ('fne', KM + 'KMM, REKEY_ACK (Rekey Acknowledge), llId = 48207, ackMessageId = $1E, numOfStatus = 1'),
          ('fne', KM + 'KMM, REKEY_ACK (Rekey Acknowledge), llId = 48207, algId = $84, kId = $03E9, status = $00 (CMD_PERFORMED (Command Performed))')])
assert s['result'] == 'ok' and 'missed 2 of 7 blocks' in s['steps'][2]['title'], s
print('lost blocks ok')
