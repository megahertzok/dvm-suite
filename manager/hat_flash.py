#!/usr/bin/env python3
"""Puts new firmware on a hotspot hat that sits on the Pi's pins.

  hat_flash.py flash BOARD PORT      BOARD is a name from firmware/
  hat_flash.py restore FILE PORT     FILE is a saved copy in /var/lib/dvm-firmware

Runs as root, from dvm-job. The chip's own loader lives in ROM and cannot be
erased, so a flash that stops halfway can always be run again.
"""
import fcntl, glob, hashlib, json, os, re, struct, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
SAVED = os.environ.get('DVM_FW_SAVED', '/var/lib/dvm-firmware')
BOOT, RESET = 20, 21            # the Pi pins every MMDVM hat uses for this
CHIPS = ('pinctrl-bcm2711', 'pinctrl-bcm2835', 'pinctrl-rp1')
SIZE = 65536                    # the smallest chip on these hats, and DVM fits in it
START = 0x08000000


class Stop(Exception):
    pass


class Pins:
    """Holds the two pins through the kernel's GPIO interface, so pin numbers
    never depend on the OS version."""
    def __init__(self):
        for path in sorted(glob.glob('/dev/gpiochip*')):
            fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
            info = bytearray(68)
            fcntl.ioctl(fd, 0x8044B401, info)
            if info[32:64].split(b'\0')[0].decode() in CHIPS:
                break
            os.close(fd)
        else:
            raise Stop('The Pi\'s pins were not found. This works on a Raspberry Pi with the hat on its pins.')
        req = bytearray(592)
        struct.pack_into('<2I', req, 0, BOOT, RESET)
        req[256:267] = b'dvm-manager'
        struct.pack_into('<Q', req, 288, 1 << 3)                 # output
        struct.pack_into('<I', req, 296, 1)                      # one attribute: start values
        struct.pack_into('<IIQQ', req, 320, 2, 0, 0b10, 0b11)    # run normally, not in reset
        struct.pack_into('<I', req, 560, 2)
        try:
            fcntl.ioctl(fd, 0xC250B407, req)
        except OSError as e:
            raise Stop('Pins 20 and 21 are in use by something else (%s).' % e.strerror)
        finally:
            os.close(fd)
        self.fd = struct.unpack_from('<i', req, 588)[0]

    def set(self, boot, reset):
        fcntl.ioctl(self.fd, 0xC010B40F, bytearray(struct.pack('<QQ', boot | reset << 1, 0b11)))

    def loader(self, on):
        self.set(int(on), 1); time.sleep(0.05)
        self.set(int(on), 0); time.sleep(0.1)
        self.set(int(on), 1); time.sleep(0.3)

    def close(self):
        os.close(self.fd)


class NoPins:
    def loader(self, on): pass
    def close(self): pass


def tool(*a):
    mode = ['-m', '8n1'] if os.environ.get('DVM_FW_TEST') else []      # a pretend port has no parity
    r = subprocess.run(['stm32flash', '-b', '57600', *mode, *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=300)
    return r.returncode, r.stdout


def last(out):
    L = [l.split('\r')[-1].strip() for l in out.split('\n')]
    return next((l for l in reversed(L) if l and not l.startswith(('http', 'stm32flash'))), 'no answer')


def board_info():
    return json.load(open(os.path.join(HERE, 'firmware', 'firmware.json')))


def check_image(data, board=None):
    """The first two words of a good image: a stack address in RAM and a start address in flash."""
    sp, pc = struct.unpack_from('<II', data)
    if not (0x20000000 < sp <= 0x20005000 and START < pc < START + SIZE):
        raise Stop('That file is not firmware for this board.')
    if board and ('[%s]' % board).encode() not in data and not (board == 'MMDVM_HS_Dual_Hat' and b'[MMDVM_HS_Hat]' in data):
        raise Stop('That firmware is for a different board.')


def identify(port):
    sys.path.insert(0, HERE)
    from dvmm import board
    time.sleep(2)
    return board.probe(port, secs=8)


def main(do, what, port):
    if not re.fullmatch(r'/dev/(ttyAMA|ttyS)\d{1,2}|/dev/serial0', port) and not os.environ.get('DVM_FW_TEST'):
        raise Stop('Flashing works on a hat on the Pi\'s own serial port, not on ' + port + '.')
    info = board_info()
    if do == 'flash':
        if what not in info['boards']:
            raise Stop('There is no firmware here for that board.')
        image = os.path.join(HERE, 'firmware', what + '.bin')
        data = open(image, 'rb').read()
        if hashlib.sha256(data).hexdigest() != info['boards'][what]:
            raise Stop('The firmware file is damaged. Update DVM Manager and try again.')
        check_image(data, what)
    else:
        if not re.fullmatch(r'hat-\d{8}-\d{6}\.bin', what) or not os.path.exists(os.path.join(SAVED, what)):
            raise Stop('That saved copy is not here.')
        image = os.path.join(SAVED, what)
        data = open(image, 'rb').read()
        check_image(data)
    if len(data) > SIZE:
        raise Stop('That firmware is too big for this board.')

    pins = NoPins() if os.environ.get('DVM_FW_TEST') else Pins()
    try:
        print('==> Waking the board\'s loader', flush=True)
        for n in range(3):
            pins.loader(True)
            rc, out = tool(port)
            if rc == 0 and 'Device ID' in out:
                break
        else:
            raise Stop('The board\'s loader did not answer, so nothing was changed. Many hats need the two JP1 pads (J1 on some) bridged to flash. (%s)' % last(out))
        chip = re.search(r'Device ID\s*:\s*0x([0-9a-fA-F]+) \((.*)\)', out)
        print('Chip: ' + (chip.group(2) if chip else 'unknown'), flush=True)
        if not chip or chip.group(1).lower() not in ('0410', '410'):
            raise Stop('This is not the chip this firmware is for, so nothing was changed.')

        if do == 'flash':
            print('==> Saving the firmware that is on it now', flush=True)
            os.makedirs(SAVED, exist_ok=True)
            keep = os.path.join(SAVED, time.strftime('hat-%Y%m%d-%H%M%S.bin'))
            pins.loader(True)
            rc, out = tool('-r', keep, '-S', '0x%08x:%d' % (START, SIZE), port)
            if rc or os.path.getsize(keep) != SIZE:
                if os.path.exists(keep):
                    os.remove(keep)
                raise Stop('Could not read the old firmware, so nothing was changed. The chip may be read-protected. (%s)' % last(out))
            old = open(keep, 'rb').read()
            name = re.search(rb'(Digital Voice Modem|MMDVM|ZUMspot|Nano)[\x20-\x7e]{8,160}', old)
            with open(keep[:-4] + '.txt', 'w') as f:
                f.write(name.group(0).decode() if name else 'Unknown firmware')
            print('Saved as ' + os.path.basename(keep), flush=True)

        print('==> Writing and checking. Keep the power on.', flush=True)
        for n in range(3):
            pins.loader(True)
            rc, out = tool('-v', '-w', image, port)
            if rc == 0 and 'Done' in out:
                break
            print('Try %d stopped: %s' % (n + 1, last(out)), flush=True)
        else:
            raise Stop('The write did not finish. The board is not broken: press Flash again. (%s)' % last(out))
        print('Wrote %d bytes, and read them back to check.' % len(data), flush=True)
    finally:
        pins.loader(False)
        pins.close()
    print('==> Asking the board what it runs', flush=True)
    b = identify(port)
    print('Board says: ' + (b['text'] or b['kind']), flush=True)
    with open(os.path.join(SAVED, 'last.json'), 'w') as f:
        json.dump(dict(b, at=time.time()), f)
    if do == 'flash' and (b['kind'] != 'dvm' or info['built'] not in b['text']):
        raise Stop('The write was good, but the board did not answer with the new version. Power the Pi off and on, then identify the board.')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 4 or sys.argv[1] not in ('flash', 'restore'):
            raise Stop(__doc__)
        main(*sys.argv[1:])
    except (Stop, OSError, subprocess.TimeoutExpired) as e:
        print('Stopped: %s' % e, flush=True)
        sys.exit(1)
