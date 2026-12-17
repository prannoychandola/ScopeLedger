import os, secrets, hashlib, hmac, base64, json, time
from fastapi import HTTPException

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return salt + ":" + key.hex()

def verify_password(password, encoded):
    return hmac.compare_digest(password_hash(password, encoded.split(":")[0]), encoded)

def b64(data): return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
def unb64(text): return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

def issue(email, secret, ttl=3600):
    body = b64(json.dumps({"sub": email, "exp": int(time.time())+ttl}, separators=(",",":")).encode())
    sig = b64(hmac.digest(secret.encode(), body.encode(), "sha256"))
    return body + "." + sig

def subject(token, secret):
    try:
        body, sig = token.split(".")
        expected = b64(hmac.digest(secret.encode(), body.encode(), "sha256"))
        if not hmac.compare_digest(sig, expected): raise ValueError()
        payload = json.loads(unb64(body))
        if payload["exp"] <= int(time.time()): raise ValueError()
        return payload["sub"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Invalid or expired session")

