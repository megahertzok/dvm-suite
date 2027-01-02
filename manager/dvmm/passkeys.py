"""WebAuthn registration and sign-in, limited to what DVM Manager needs. From ConvWatch, by the same author.

A passkey belongs to one web address, so they only work at the public address."""
import base64, hashlib, json, os, secrets, struct, threading, time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa


class Refused(Exception):
    pass


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s):
    try:
        return base64.urlsafe_b64decode(str(s) + "=" * (-len(str(s)) % 4))
    except ValueError:
        raise Refused("The passkey reply was malformed.")


def cbor(d, i=0, depth=0):
    """Decode one item at i; returns (value, next index)."""
    if depth > 8:
        raise ValueError("nesting")
    head, i = d[i], i + 1
    major, n = head >> 5, head & 31
    if 24 <= n <= 27:
        size = 1 << (n - 24)
        if i + size > len(d):
            raise ValueError("short")
        n, i = int.from_bytes(d[i:i + size], "big"), i + size
    elif n > 27:
        raise ValueError("length")
    if major == 0:
        return n, i
    if major == 1:
        return -1 - n, i
    if major in (2, 3):
        if i + n > len(d):
            raise ValueError("short")
        return (d[i:i + n] if major == 2 else d[i:i + n].decode()), i + n
    if major == 4:
        out = []
        for _ in range(n):
            v, i = cbor(d, i, depth + 1)
            out.append(v)
        return out, i
    if major == 5:
        out = {}
        for _ in range(n):
            k, i = cbor(d, i, depth + 1)
            out[k], i = cbor(d, i, depth + 1)
        return out, i
    if major == 7 and n in (20, 21, 22):
        return {20: False, 21: True, 22: None}[n], i
    raise ValueError("type")


def verify(cose, sig, data):
    num = lambda b: int.from_bytes(b, "big")
    kty, alg = cose.get(1), cose.get(3)
    if (kty, alg, cose.get(-1)) == (2, -7, 1):
        ec.EllipticCurvePublicNumbers(num(cose[-2]), num(cose[-3]), ec.SECP256R1()).public_key().verify(
            sig, data, ec.ECDSA(hashes.SHA256()))
    elif (kty, alg, cose.get(-1)) == (1, -8, 6):
        ed25519.Ed25519PublicKey.from_public_bytes(cose[-2]).verify(sig, data)
    elif (kty, alg) == (3, -257):
        rsa.RSAPublicNumbers(num(cose[-2]), num(cose[-1])).public_key().verify(
            sig, data, padding.PKCS1v15(), hashes.SHA256())
    else:
        raise Refused("That type of passkey is not supported.")


class Store:
    def __init__(self, folder, write):
        self.path, self.links, self.write = os.path.join(folder, "passkeys.json"), os.path.join(folder, "enroll.json"), write
        self.mu, self.open = threading.RLock(), {}

    def load(self, path=None):
        try:
            with open(path or self.path) as f:
                return json.load(f)
        except FileNotFoundError:
            return []

    def all(self):
        return self.load()

    def remove(self, pid):
        with self.mu:
            left = [p for p in self.load() if p["id"] != pid]
            self.write(self.path, json.dumps(left))

    def drop_user(self, uid):
        with self.mu:
            self.write(self.path, json.dumps([p for p in self.load() if p.get("user") != uid]))

    # A one-time link is the only way to add a passkey, and it belongs to one user.
    def make_link(self, host, uid):
        token = secrets.token_urlsafe(24)
        with self.mu:
            links = [x for x in self.load(self.links) if x["exp"] > time.time()][-19:]
            links.append({"user": uid, "hash": hashlib.sha256(token.encode()).hexdigest(), "exp": time.time() + 900})
            self.write(self.links, json.dumps(links))
        return f"https://{host}/#enroll={token}"

    def link_ok(self, token, use=False):
        h = hashlib.sha256(str(token).encode()).hexdigest()
        with self.mu:
            links = [x for x in self.load(self.links) if x["exp"] > time.time()]
            ok = next((x.get("user") for x in links if x["hash"] == h), None)
            if ok and use:
                self.write(self.links, json.dumps([x for x in links if x["hash"] != h]))
        return ok

    def challenge(self, purpose):
        c = b64(secrets.token_bytes(32))
        with self.mu:
            now = time.time()
            self.open = {k: v for k, v in self.open.items() if v[1] > now}
            if len(self.open) > 200:
                raise Refused("Too many sign-in attempts at once. Try again in five minutes.")
            self.open[c] = (purpose, now + 300)
        return c

    def client(self, raw, kind, purpose, host):
        try:
            c = json.loads(raw)
            ok = c["type"] == kind and c["origin"] == f"https://{host}" and not c.get("crossOrigin")
            with self.mu:
                got = self.open.pop(c["challenge"], None)
        except (ValueError, KeyError, TypeError):
            raise Refused("The passkey reply was malformed.")
        if not ok or not got or got[0] != purpose or got[1] < time.time():
            raise Refused("That sign-in request expired. Try again.")

    @staticmethod
    def auth(data, host):
        if len(data) < 37 or data[:32] != hashlib.sha256(host.encode()).digest():
            raise Refused("That passkey belongs to another site.")
        if data[32] & 5 != 5:  # user present and verified
            raise Refused("The passkey did not confirm it was you.")
        return struct.unpack(">I", data[33:37])[0]

    def register(self, body, host):
        token = body.get("token", "")
        self.client(unb64(body.get("client")), "webauthn.create", "new", host)
        try:
            att, _ = cbor(unb64(body.get("attestation")))
            data = att["authData"]
            count = self.auth(data, host)
            if not data[32] & 0x40:
                raise ValueError
            n = struct.unpack(">H", data[53:55])[0]
            cid, (cose, end) = data[55:55 + n], cbor(data, 55 + n)
            if len(cid) != n or not n or cose.get(3) not in (-7, -8, -257):
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error, UnicodeDecodeError):
            raise Refused("The passkey reply was malformed.")
        with self.mu:
            owner = self.link_ok(token, use=True)
            if not owner:
                raise Refused("That link expired or was already used. Make a new one.")
            ks = [p for p in self.load() if p["id"] != b64(cid)]
            ks.append({"id": b64(cid), "user": owner, "key": b64(data[55 + n:end]), "count": count, "added": int(time.time()),
                       "name": str(body.get("name", "")).strip()[:40] or "Passkey"})
            self.write(self.path, json.dumps(ks))

    def sign_in(self, body, host, purpose="login"):
        raw, data = unb64(body.get("client")), unb64(body.get("auth"))
        self.client(raw, "webauthn.get", purpose, host)
        count = self.auth(data, host)
        with self.mu:
            ks = self.load()
            p = next((p for p in ks if p["id"] == body.get("id")), None)
            if not p:
                raise Refused("DVM Manager does not know that passkey. It may have been removed.")
            try:
                verify(cbor(unb64(p["key"]))[0], unb64(body.get("signature")), data + hashlib.sha256(raw).digest())
            except (InvalidSignature, ValueError, KeyError, TypeError):
                raise Refused("The passkey signature was not valid.")
            if (count or p["count"]) and count <= p["count"]:
                raise Refused("This passkey may have been copied, so sign-in was refused. Remove it and add it again.")
            p["count"], p["used"] = count, int(time.time())
            self.write(self.path, json.dumps(ks))
        return p
