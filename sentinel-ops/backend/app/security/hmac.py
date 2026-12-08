import hmac
import hashlib


def signature_for(secret:str , body:bytes) ->str:
    """Hex HMAC of the raw body. The header value is sha256=<hex>."""
    digest = hmac.new(secret.encode("utf-8"),body,hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(secret:str, body:bytes,header:str|None)->bool:
    """True only when the header matches the raw body.
    compare_digest does not stop at the first different character, so an
    attacker cannot measure how much of the signature they got right.
    """
    if not secret or not header:
        return False
    expected=signature_for(secret,body)
    return hmac.compare_digest(expected,header.strip())