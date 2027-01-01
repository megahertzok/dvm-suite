"""DVM's calibration mode, driven from the page.

It runs on a copy of the config, so DVM's save cannot strip the notes out of
the real one. If the page goes away, calibration quits by itself, which also
stops any test transmission.
"""
import os, pty, re, select, signal, subprocess, threading, time

LIMIT, AWAY = 180, 15      # seconds: longest key-up, page gone


class Cal:
    def __init__(self, program, config, cwd):
        self.m, s = pty.openpty()
        self.p = subprocess.Popen([program, '--cal', '-c', config], stdin=s, stdout=s, stderr=s, cwd=cwd, start_new_session=True)
        os.close(s)
        self.text, self.seen, self.tx_since, self.why = '', time.time(), None, ''
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while self.p.poll() is None:
            if select.select([self.m], [], [], 0.3)[0]:
                try:
                    self.text = (self.text + os.read(self.m, 4096).decode(errors='replace').replace('\r', ''))[-20000:]
                except OSError:
                    break
            if time.time() - self.seen > AWAY:
                self.why = 'The page went away, so it stopped.'; self.stop()
            elif self.tx_since and time.time() - self.tx_since > LIMIT:
                self.send(' '); self.text += '\n[Stopped transmitting after %d seconds]\n' % LIMIT
        try:
            os.close(self.m)
        except OSError:
            pass

    def running(self):
        return self.p.poll() is None

    def send(self, keys):
        if not re.fullmatch(r"[A-Za-z0-9 `!)]|-?\d{1,6}\n", keys):
            raise ValueError('Not a calibration key.')
        if keys == ' ':
            self.tx_since = None if self.tx_since else time.time()
        os.write(self.m, keys.encode())

    def stop(self):
        if self.running():
            try:
                os.write(self.m, b'\n'); time.sleep(0.1); os.write(self.m, b'q')
                self.p.wait(4)
            except (OSError, subprocess.TimeoutExpired):
                self.p.send_signal(signal.SIGKILL); self.p.wait()
        self.tx_since = None
