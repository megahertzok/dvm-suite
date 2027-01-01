"""DVM's calibration mode, driven from the page.

It runs on a copy of the config, so DVM's save cannot strip the notes out of
the real one. If the page goes away, calibration quits by itself, which also
stops any test transmission.
"""
import os, pty, re, select, signal, subprocess, threading, time

LIMIT, AWAY = 180, 75      # seconds: longest key-up, page gone (a hidden tab may only check in once a minute)
STEP, REACH = 150, 4000    # Hz: sweep step, farthest it looks
NONE = 12.0                # the error rate to assume when nothing decodes
EDGE = 5.0                 # the error rate that counts as the edge of the good range


class Quit(Exception):
    pass


class Cal:
    def __init__(self, program, config, cwd, done=None):
        self.done = done
        self.m, s = pty.openpty()
        self.p = subprocess.Popen([program, '--cal', '-c', config], stdin=s, stdout=s, stderr=s, cwd=cwd, start_new_session=True)
        os.close(s)
        self.text, self.seen, self.tx_since, self.why = '', time.time(), None, ''
        self.part, self.heard, self.auto, self.sweeper, self.ready = '', [], None, None, False
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while self.p.poll() is None:
            if select.select([self.m], [], [], 0.3)[0]:
                try:
                    new = os.read(self.m, 4096).decode(errors='replace').replace('\r', '')
                    self.text = (self.text + new)[-20000:]
                    *lines, self.part = (self.part + new).split('\n')
                    for ln in lines:
                        self._line(ln)
                except OSError:
                    break
            if time.time() - self.seen > AWAY:
                self.why = 'The page went away, so it stopped.'; self.stop()
            elif self.tx_since and time.time() - self.tx_since > LIMIT:
                self.send(' '); self.text += '\n[Stopped transmitting after %d seconds]\n' % LIMIT
        self.p.wait()
        try:
            os.close(self.m)
        except OSError:
            pass
        if self.done:
            self.done()

    def _line(self, ln):
        m = re.search(r'BER \(errs\): ([\d.]+)%', ln)
        if m or 'uncorrectable audio' in ln:
            self.heard = (self.heard + [(time.time(), float(m.group(1)) if m else NONE)])[-200:]
        elif 'General Commands:' in ln:
            self.ready = True
        elif 'Modem start transmitting' in ln:
            self.tx_since = time.time()
        elif 'Modem stop transmitting' in ln:
            self.tx_since = None

    # ---- the automatic sweep ------------------------------------------------
    def sweep(self):
        if self.sweeper and self.sweeper.is_alive():
            return
        self.transmit(False)
        self.auto = dict(state='listening', points=[], offset=0)
        self.sweeper = threading.Thread(target=self._sweep, daemon=True)
        self.sweeper.start()

    def cancel(self):
        if self.auto and self.auto['state'] in ('listening', 'measuring', 'again'):
            self.auto['state'] = 'stopped'

    def _go(self, offset, key='F'):
        if not self.running() or self.auto and self.auto['state'] == 'stopped' and key == 'F':
            raise Quit('Stopped.')
        self.send(key); self.send('%d\n' % offset)
        if key == 'F':
            self.auto['offset'] = offset

    def _measure(self, offset, secs=0.75, keep=True):
        """Average error rate at this offset. A P25 voice frame comes every 0.18 s."""
        self._go(offset)
        time.sleep(0.4)
        t = time.time(); time.sleep(secs)
        got = [b for at, b in self.heard if at >= t]
        ber = sum(got) / len(got) if len(got) * 0.18 > secs * 0.4 else NONE
        if keep:
            self.auto['points'] = sorted([p for p in self.auto['points'] if p[0] != offset] + [[offset, round(min(ber, NONE), 2)]])
        return ber

    def _wait(self, offsets, secs):
        """Listen on each offset in turn until a radio is heard."""
        end = time.time() + secs
        while time.time() < end:
            for o in offsets:
                if self._measure(o, 0.6, keep=False) < NONE:
                    return o
        raise Quit('No radio was heard. Check its frequency, that it sends P25, and that it is a few feet away.')

    def _walk(self, home, step):
        """Step away from a good offset until it goes bad, and return where that happened."""
        while True:
            last, o, bad, edge = self._measure(home), home, 0, None
            while bad < 2 and abs(o + step) <= REACH:
                o += step
                ber = self._measure(o)
                if ber >= EDGE:
                    bad += 1
                    if edge is None:
                        edge = o if ber <= last else round(o - step + step * max(0, EDGE - last) / (ber - last))
                else:
                    bad, edge = 0, None
                last = ber
            if self._measure(home, 0.6, keep=False) < NONE:      # the radio is still there, so that edge is real
                return o if edge is None else edge
            self.auto['state'] = 'again'
            self._wait([home], 90)
            self.auto['state'] = 'measuring'

    def _sweep(self):
        a = self.auto
        try:
            self.send('b'); time.sleep(0.5)
            hunt = [0] + [s * n for n in range(500, REACH - 499, 500) for s in (1, -1)]
            home = self._wait(hunt, 120)
            a['state'] = 'measuring'
            # start from the best of the neighbors, so a first catch at the very edge still works
            home = min((self._measure(o), abs(o - home), o) for o in (home - 300, home, home + 300))[2]
            high, low = self._walk(home, STEP), self._walk(home, -STEP)
            best = round((high + low) / 2 / 5) * 5
            ber = self._measure(best, 2.0, keep=False)
            if ber >= NONE:
                a['state'] = 'again'; self._wait([best], 90); ber = self._measure(best, 2.0, keep=False)
            a.update(state='done', best=best, ber=round(ber, 2), low=low, high=high)
        except (Quit, OSError, ValueError) as e:
            if a['state'] != 'stopped':
                a.update(state='failed', why=str(e))

    # ---- the board's transmitter ---------------------------------------------
    def transmit(self, on, offset=None):
        """Key the 1011 Hz pattern. Changing anything drops the key, so it goes off, then on."""
        if self.tx_since:
            self.send(' '); self._until(lambda: not self.tx_since)
        if offset is not None:
            self._go(offset, 'f'); time.sleep(0.1)
        if on:
            # P turns duplex on, which one-antenna firmware refuses; ) turns it back off
            self.send('P'); time.sleep(0.15); self.send(')'); time.sleep(0.15); self.send(' ')
            if not self._until(lambda: self.tx_since):
                raise ValueError('The board did not start transmitting.')

    @staticmethod
    def _until(fn, secs=2):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return True
            time.sleep(0.03)
        return False

    def running(self):
        return self.p.poll() is None

    def send(self, keys):
        if not re.fullmatch(r"[A-Za-z0-9 `!)]|-?\d{1,6}\n", keys):
            raise ValueError('Not a calibration key.')
        os.write(self.m, keys.encode())

    def stop(self):
        if self.running():
            try:
                self.cancel(); os.write(self.m, b'\n'); time.sleep(0.1); os.write(self.m, b'q')
                self.p.wait(4)
            except (OSError, subprocess.TimeoutExpired):
                self.p.send_signal(signal.SIGKILL); self.p.wait()
        self.tx_since = None
