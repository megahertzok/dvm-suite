#!/usr/bin/env python3
"""Flashes a pretend STM32 hat with the real stm32flash program."""
import json, os, pty, re, subprocess, sys, tempfile, threading, tty
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACK, NAK, BASE = b'\x79', b'\x1f', 0x08000000


class Chip(threading.Thread):
    """Answers the ROM loader's protocol (ST AN3155), or as DVM firmware when it is running."""
    def __init__(self, image, chip=0x410, fail_writes=0, protected=False):
        super().__init__(daemon=True)
        self.m, self.s = pty.openpty(); tty.setraw(self.s)
        self.port, self.chip, self.fail, self.protected = os.ttyname(self.s), chip, fail_writes, protected
        self.flash = bytearray(b'\xff' * 131072); self.flash[:len(image)] = image
        self.loading, self.buf, self.wrote = False, b'', 0

    def rd(self, n):
        while len(self.buf) < n:
            self.buf += os.read(self.m, 1024)
        r, self.buf = self.buf[:n], self.buf[n:]
        return r

    def wr(self, b): os.write(self.m, b)

    def addr(self):
        a = self.rd(5); return int.from_bytes(a[:4], 'big') - BASE

    def run(self):
        while True:
            c = self.rd(1)[0]
            if c == 0x7F:
                self.loading = True; self.wr(ACK); continue
            if c == 0xFE:
                self.loading = False; self.rd(2)
                t = re.search(rb'Digital Voice Modem[\x20-\x7e]+', self.flash)
                if t: self.wr(bytes([0xFE, 21 + len(t.group(0)), 0, 4, 2]) + bytes(16) + t.group(0))
                continue
            if c == 0xE0: self.rd(2); continue
            if not self.loading: continue
            if self.rd(1)[0] != c ^ 0xFF: self.wr(NAK); continue
            if c == 0x00: self.wr(ACK + bytes([11, 0x22, 0, 1, 2, 0x11, 0x21, 0x31, 0x43, 0x63, 0x73, 0x82, 0x92]) + ACK)
            elif c == 0x01: self.wr(ACK + b'\x22\0\0' + ACK)
            elif c == 0x02: self.wr(ACK + b'\x01' + self.chip.to_bytes(2, 'big') + ACK)
            elif c == 0x11:
                if self.protected: self.wr(NAK); continue
                self.wr(ACK); a = self.addr(); self.wr(ACK); n = self.rd(2)[0] + 1
                self.wr(ACK + bytes(self.flash[a:a + n] if 0 <= a < 131072 else bytes(n)))
            elif c == 0x31:
                if self.fail and self.wrote > 20: self.fail -= 1; self.wrote = 0; self.wr(NAK); continue
                self.wr(ACK); a = self.addr(); self.wr(ACK); n = self.rd(1)[0] + 1; d = self.rd(n); self.rd(1)
                if 0 <= a < 131072: self.flash[a:a + n] = d
                self.wrote += 1; self.wr(ACK)
            elif c == 0x43:
                self.wr(ACK); n = self.rd(1)[0]
                if n == 0xFF: self.rd(1); self.flash[:] = b'\xff' * 131072
                else:
                    for p in self.rd(n + 1): self.flash[p * 1024:p * 1024 + 1024] = b'\xff' * 1024
                    self.rd(1)
                self.wr(ACK)
            elif c == 0x21: self.wr(ACK); self.addr(); self.wr(ACK)
            else: self.wr(NAK)


def go(chip, do, what, T):
    r = subprocess.run([sys.executable, here + '/hat_flash.py', do, what, chip.port], capture_output=True, text=True, timeout=300,
                       env=dict(os.environ, DVM_FW_TEST='1', DVM_FW_SAVED=T))
    return r.returncode, r.stdout + r.stderr


def ok(name, cond, info=''):
    print('%s %s' % ('ok  ' if cond else 'FAIL', name), '' if cond else info, flush=True)
    if not cond: raise SystemExit(1)


T = tempfile.mkdtemp()
new = open(here + '/firmware/MMDVM_HS_Hat.bin', 'rb').read()
old = new.replace(b'21:20:11 Dec  7 2026', b'00:44:09 Mar 11 2022')
c = Chip(old); c.start()
rc, out = go(c, 'flash', 'MMDVM_HS_Hat', T)
ok('flash an old hat', rc == 0 and c.flash[:len(new)] == new, out)
ok('the board answers with the new version', 'Dec  7 2026' in out, out)
saved = [f for f in os.listdir(T) if f.endswith('.bin')]
ok('the old firmware was saved first', len(saved) == 1 and open(T + '/' + saved[0], 'rb').read()[:len(old)] == old, saved)
ok('and is labeled', 'Mar 11 2022' in open(T + '/' + saved[0][:-4] + '.txt').read())
rc, out = go(c, 'restore', saved[0], T)
ok('put the old one back', rc == 0 and c.flash[:len(old)] == old, out)
ok('only saved copies can be restored', go(c, 'restore', '../../etc/passwd', T)[0] == 1 and c.flash[:len(old)] == old)
c = Chip(old, fail_writes=1); c.start(); rc, out = go(c, 'flash', 'MMDVM_HS_Hat', tempfile.mkdtemp())
ok('a write that stops halfway is tried again', rc == 0 and 'Try 1 stopped' in out and c.flash[:len(new)] == new, out)
c = Chip(old, chip=0x413); c.start(); rc, out = go(c, 'flash', 'MMDVM_HS_Hat', tempfile.mkdtemp())
ok('the wrong chip is left alone', rc == 1 and c.flash[:len(old)] == old, out)
c = Chip(old, protected=True); c.start(); rc, out = go(c, 'flash', 'MMDVM_HS_Hat', tempfile.mkdtemp())
ok('no saved copy, no flash', rc == 1 and c.flash[:len(old)] == old, out)
print('flash ok')
