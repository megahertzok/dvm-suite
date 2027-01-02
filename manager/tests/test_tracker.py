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
