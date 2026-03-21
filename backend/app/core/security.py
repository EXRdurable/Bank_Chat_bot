import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from .config import SECRET_KEY, TOKEN_TTL_SECONDS


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode('utf-8').rstrip('=')


def _b64decode(data: str) -> bytes:
    padding = '=' * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_secret(raw_value: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac('sha256', raw_value.encode('utf-8'), salt, 120_000)
    return f'{_b64encode(salt)}:{_b64encode(digest)}'


def verify_secret(raw_value: str, stored_hash: str | None) -> bool:
    if not stored_hash or ':' not in stored_hash:
      return False
    salt_b64, digest_b64 = stored_hash.split(':', 1)
    salt = _b64decode(salt_b64)
    expected = _b64decode(digest_b64)
    actual = hashlib.pbkdf2_hmac('sha256', raw_value.encode('utf-8'), salt, 120_000)
    return hmac.compare_digest(actual, expected)


def create_access_token(payload: dict[str, Any], ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    data = dict(payload)
    data['exp'] = int(time.time()) + ttl_seconds
    body = json.dumps(data, separators=(',', ':')).encode('utf-8')
    body_b64 = _b64encode(body)
    signature = hmac.new(SECRET_KEY.encode('utf-8'), body_b64.encode('utf-8'), hashlib.sha256).digest()
    return f'{body_b64}.{_b64encode(signature)}'


def decode_access_token(token: str) -> dict[str, Any]:
    body_b64, signature_b64 = token.split('.', 1)
    expected = hmac.new(SECRET_KEY.encode('utf-8'), body_b64.encode('utf-8'), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64decode(signature_b64)):
        raise ValueError('Invalid token signature')
    payload = json.loads(_b64decode(body_b64).decode('utf-8'))
    if int(payload.get('exp', 0)) < int(time.time()):
        raise ValueError('Token has expired')
    return payload


def generate_account_number() -> str:
    return ''.join(secrets.choice('0123456789') for _ in range(12))
