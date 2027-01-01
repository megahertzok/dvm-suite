"""Ask a hotspot board what firmware it runs.

DVM firmware answers frames that start with FE, stock MMDVM answers E0. So try
both, and whichever one talks back is what is on the board.
"""
import os, re, select, termios, time

SPEEDS = {9600: termios.B9600, 38400: termios.B38400, 57600: termios.B57600, 115200: termios.B115200, 230400: termios.B230400, 460800: termios.B460800}


def _frame(buf, start):
    """First complete version reply in buf: start, length, 0x00, ..."""
    for i in range(len(buf) - 3):
        if buf[i] == start and buf[i + 2] == 0 and buf[i + 1] >= 5 and len(buf) >= i + buf[i + 1]:
            return buf[i:i + buf[i + 1]]
    return None


def probe(port, speed=115200, secs=6):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        a = termios.tcgetattr(fd)
        a[0] = a[1] = a[3] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        a[4] = a[5] = SPEEDS.get(speed, termios.B115200)
        termios.tcsetattr(fd, termios.TCSANOW, a)
        termios.tcflush(fd, termios.TCIOFLUSH)
        end, n, any_data = time.time() + secs, 0, False
        while time.time() < end:
            start = (0xFE, 0xE0)[n % 2]
            n += 1
            os.write(fd, bytes([start, 3, 0]))
            buf, stop = b'', time.time() + 0.7
            while time.time() < stop:
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        buf += os.read(fd, 512)
                    except BlockingIOError:
                        pass
                f = _frame(buf, start)
                if f:
                    return _describe(f, start)
            any_data = any_data or bool(buf)
        return dict(kind='garbled' if any_data else 'silent', text='')
    finally:
        os.close(fd)


def _describe(f, start):
    body = f[21:] if start == 0xFE else f[4:]
    text = max(re.findall(rb'[\x20-\x7e]{4,}', body) or [b''], key=len).decode().strip()
    return dict(kind='dvm' if start == 0xFE else 'mmdvm', proto=f[3], text=text, dual='dual' in text.lower())
