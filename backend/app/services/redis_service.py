import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.config import REDIS_URL

try:
    import redis
except ImportError:
    redis = None


@dataclass
class PendingState:
    kind: str
    data: dict
    expires_at: datetime


class RedisService:
    _store: dict[str, PendingState] = {}
    _client = None
    _status = None

    def __init__(self) -> None:
        if RedisService._status is None:
            self._initialize_backend()

    @classmethod
    def _initialize_backend(cls) -> None:
        if not REDIS_URL:
            cls._status = {
                'mode': 'memory_cache',
                'working': True,
                'detail': 'REDIS_URL is not configured. Using in-process memory cache.',
            }
            return

        if redis is None:
            cls._status = {
                'mode': 'memory_cache',
                'working': False,
                'detail': 'redis package is not installed. Using in-process memory cache.',
            }
            return

        try:
            cls._client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
            cls._client.ping()
            cls._status = {
                'mode': 'redis',
                'working': True,
                'detail': f'Redis is connected via {REDIS_URL}.',
            }
        except Exception as exc:
            cls._client = None
            cls._status = {
                'mode': 'memory_cache',
                'working': False,
                'detail': f'Redis connection failed: {exc}. Using in-process memory cache.',
            }

    def _key(self, user_id: int) -> str:
        return f'pending:{user_id}'

    def set_pending_state(self, user_id: int, kind: str, data: dict, ttl_seconds: int = 600) -> None:
        key = self._key(user_id)
        if self._client is not None:
            payload = json.dumps({'kind': kind, 'data': data})
            self._client.setex(key, ttl_seconds, payload)
            return

        self._store[key] = PendingState(
            kind=kind,
            data=data,
            expires_at=datetime.utcnow() + timedelta(seconds=ttl_seconds),
        )

    def get_pending_state(self, user_id: int) -> dict | None:
        key = self._key(user_id)
        if self._client is not None:
            raw = self._client.get(key)
            return json.loads(raw) if raw else None

        state = self._store.get(key)
        if not state:
            return None
        if datetime.utcnow() >= state.expires_at:
            self.clear_pending_state(user_id)
            return None
        return {'kind': state.kind, 'data': state.data}

    def clear_pending_state(self, user_id: int) -> None:
        key = self._key(user_id)
        if self._client is not None:
            self._client.delete(key)
            return
        self._store.pop(key, None)

    def get_status(self) -> dict:
        return dict(self._status or {
            'mode': 'memory_cache',
            'working': False,
            'detail': 'Redis status is unavailable.',
        })
