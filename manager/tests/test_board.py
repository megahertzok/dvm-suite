#!/usr/bin/env python3
"""Board identification against fake boards on a pseudo-terminal."""
import os, pty, sys, threading, tty
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dvmm.board import probe


def fake(start, reply, noise=b''):
    m, s = pty.openpty(); tty.setraw(s)
    def run():
        buf = b''
        while True:
            try:
                buf += os.read(m, 64)
            except OSError:
                return
            while len(buf) >= 3:
                q, buf = buf[:3], buf[3:]
                if start is None:
                    if noise: os.write(m, noise)
                elif q == bytes([start, 3, 0]):
                    for i in range(0, len(reply), 7):
                        os.write(m, reply[i:i + 7])
    threading.Thread(target=run, daemon=True).start()
    return os.ttyname(s), s


d = b'Digital Voice Modem DSP Hotspot [MMDVM_HS_Dual_Hat] (ADF7021, DMR, P25, NXDN, CW Id)'
r = bytes([0xFE, 21 + len(d), 0, 4, 2]) + bytes(16) + d
p, k = fake(0xFE, r); x = probe(p); assert (x['kind'], x['proto'], x['dual'], x['text']) == ('dvm', 4, True, d.decode()), x
m = b'MMDVM_HS_Hat-v1.5.2 20201108 14.7456MHz ADF7021 FW by CA6JAU'
p, k2 = fake(0xE0, bytes([0xE0, 4 + len(m), 0, 1]) + m); x = probe(p); assert (x['kind'], x['text'], x['dual']) == ('mmdvm', m.decode(), False), x
p, k3 = fake(None, b''); assert probe(p, secs=1.5)['kind'] == 'silent'
p, k4 = fake(None, b'', b'\x81\x13\x99'); assert probe(p, secs=1.5)['kind'] == 'garbled'
print('board ok')
