"""Keeps the key file's password off the disk.

dvmfne wants the password for its key container in its config file, in the
clear. So the copy on disk holds a placeholder, and the real config is written
only to a RAM-backed folder. The password itself is kept sealed (AES-256-GCM)
under a key made from the sign-in password. After a power cut nothing on the
card can open the key file until someone signs in.
"""
import base64, hashlib, json, os
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PLACEHOLDER = 'SEALED-BY-DVM-MANAGER'
N = 2 ** 15


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=N, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def seal(kek, salt, secret):
    nonce = os.urandom(12)
    b = lambda x: base64.b64encode(x).decode()
    return json.dumps(dict(v=1, salt=b(salt), nonce=b(nonce), data=b(AESGCM(kek).encrypt(nonce, secret.encode(), b'dvm-vault-1'))))


def unseal(text, password):
    """Return (kek, salt, secret), or None if the password is wrong."""
    d = json.loads(text)
    u = lambda k: base64.b64decode(d[k])
    salt = u('salt')
    kek = derive(password, salt)
    try:
        return kek, salt, AESGCM(kek).decrypt(u('nonce'), u('data'), b'dvm-vault-1').decode()
    except InvalidTag:
        return None
