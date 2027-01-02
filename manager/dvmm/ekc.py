"""Read and write KFDtool encrypted key containers (.ekc) the way dvmfne reads them.

File = 4-byte little-endian length, then gzip of an XML OuterContainer. The key
is PBKDF2-HMAC-SHA512 of the password; the inner XML is AES-256-CBC with the IV
in front of the ciphertext. DVM adds <UKEKs> and <LLAs> lists to the inner XML.
Anything else in an imported container is kept as it was.
"""
import base64, gzip, hashlib, os, struct
import xml.etree.ElementTree as ET
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

NS = 'http://www.w3.org/2001/04/xmlenc#'
ITER = 100000
AES256 = 0x84


class BadContainer(Exception):
    pass


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _find(node, name):
    return next((c for c in node if _local(c.tag) == name), None)


def empty():
    root = ET.Element('InnerContainer', {'version': '1.0'})
    for n in ('Keys', 'Groups'):
        ET.SubElement(root, n)
    ET.SubElement(root, 'NextKeyNumber').text = '1'
    ET.SubElement(root, 'NextGroupNumber').text = '1'
    ET.SubElement(root, 'UKEKs')
    return root


def loads(blob, password):
    try:
        outer = ET.fromstring(gzip.decompress(blob[4:]))
        kd = _find(outer, 'KeyDerivation')
        salt = base64.b64decode(_find(kd, 'Salt').text)
        it, klen = int(_find(kd, 'IterationCount').text), int(_find(kd, 'KeyLength').text)
        if klen != 32 or not 1 <= it <= 5_000_000:
            raise BadContainer('This key file uses settings this tool does not support.')
        data = base64.b64decode(_find(_find(_find(outer, 'EncryptedData'), 'CipherData'), 'CipherValue').text)
    except BadContainer:
        raise
    except Exception:
        raise BadContainer('That is not a KFDtool key container.')
    key = hashlib.pbkdf2_hmac('sha512', password.encode(), salt, it, 32)
    try:
        d = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
        plain = d.update(data[16:]) + d.finalize()
        root = ET.fromstring(plain[:-plain[-1]])
    except Exception:
        raise BadContainer('Wrong password for this key file, or the file is damaged.')
    if _local(root.tag) != 'InnerContainer':
        raise BadContainer('The key file has no key list in it.')
    return root


def dumps(root, password):
    inner = ET.tostring(root, encoding='utf-8')
    salt, iv = os.urandom(32), os.urandom(16)
    key = hashlib.pbkdf2_hmac('sha512', password.encode(), salt, ITER, 32)
    pad = 16 - len(inner) % 16
    e = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    # DVM looks for the last '>' in the file to find the end of the key list, so the filler must never hold one
    filler = os.urandom(pad - 1).replace(b'>', b'\0')
    data = iv + e.update(inner + filler + bytes([pad])) + e.finalize()
    xml = ('<?xml version="1.0" encoding="utf-8"?><OuterContainer version="1.0"><KeyDerivation>'
           '<DerivationAlgorithm>PBKDF2</DerivationAlgorithm><HashAlgorithm>SHA512</HashAlgorithm>'
           '<Salt>%s</Salt><IterationCount>%d</IterationCount><KeyLength>32</KeyLength></KeyDerivation>'
           '<EncryptedData Type="%sElement" xmlns="%s"><EncryptionMethod Algorithm="%saes256-cbc" />'
           '<CipherData><CipherValue>%s</CipherValue></CipherData></EncryptedData></OuterContainer>') % (
        base64.b64encode(salt).decode(), ITER, NS, NS, NS, base64.b64encode(data).decode())
    xml = xml.encode()
    return struct.pack('<i', len(xml)) + gzip.compress(xml)


def _val(node, name, default=''):
    c = _find(node, name)
    return c.text or default if c is not None else default


def check_value(hexkey):
    """AES key check value: lets two copies be compared without showing the key."""
    e = Cipher(algorithms.AES(bytes.fromhex(hexkey)), modes.ECB()).encryptor()
    return (e.update(bytes(16)) + e.finalize())[:3].hex().upper()


def listing(root):
    out = []
    for group, kind in (('Keys', 'TEK'), ('UKEKs', 'UKEK')):
        g = _find(root, group)
        for i, k in enumerate(g if g is not None else []):
            mat, alg = _val(k, 'Key'), int(_val(k, 'AlgorithmId', '0'))
            try:
                kcv = check_value(mat) if alg == AES256 and len(mat) == 64 else None
            except ValueError:
                kcv = None
            out.append(dict(kind=kind, index=i, name=_val(k, 'Name'), kid=int(_val(k, 'KeyId', '0')),
                            sln=int(_val(k, 'Sln', '0')), alg=alg, keyset=int(_val(k, 'KeysetId', '1')),
                            rsi=int(_val(k, 'RsiId', '0')) if kind == 'UKEK' else None, kcv=kcv,
                            kek=_val(k, 'KeyTypeKek') == 'true'))
    return out


def material(root, kind, index):
    return _val(list(_find(root, 'Keys' if kind == 'TEK' else 'UKEKs'))[index], 'Key')


def add(root, kind, name, kid, sln, hexkey, rsi=None, keyset=1):
    gname = 'Keys' if kind == 'TEK' else 'UKEKs'
    g = _find(root, gname)
    if g is None:
        g = ET.SubElement(root, gname)
    item = ET.SubElement(g, 'KeyItem' if kind == 'TEK' else 'RSIKeyItem')

    def put(k, v):
        ET.SubElement(item, k).text = str(v)
    if kind == 'TEK':
        nn = _find(root, 'NextKeyNumber')
        num = int(nn.text) if nn is not None else len(g)
        put('Id', num)
        if nn is not None:
            nn.text = str(num + 1)
    else:
        put('RsiId', rsi)
    put('Name', name)
    if kind == 'TEK':
        put('ActiveKeyset', 'true')
    put('KeysetId', keyset)
    put('Sln', sln)
    if kind == 'TEK':
        put('KeyTypeAuto', 'false'); put('KeyTypeTek', 'true'); put('KeyTypeKek', 'false')
    put('KeyId', kid)
    put('AlgorithmId', AES256)
    put('Key', hexkey.upper())


def delete(root, kind, index):
    g = _find(root, 'Keys' if kind == 'TEK' else 'UKEKs')
    g.remove(list(g)[index])
