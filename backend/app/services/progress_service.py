import asyncio
import json
import threading
import time
from dataclasses import dataclass, field
from typing import AsyncIterator


@dataclass
class ProgressSession:
    user_id: int
    queue: asyncio.Queue
    loop: asyncio.AbstractEventLoop
    created_at: float = field(default_factory=time.time)
    last_event_at: float = field(default_factory=time.time)


class ProgressService:
    HEARTBEAT_INTERVAL_SECONDS = 10
    SESSION_TTL_SECONDS = 180

    def __init__(self) -> None:
        self._sessions: dict[str, ProgressSession] = {}
        self._lock = threading.Lock()

    def _format_event(self, event: str, data: dict) -> str:
        return f'event: {event}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n'

    def _touch(self, session: ProgressSession) -> None:
        session.last_event_at = time.time()

    def _purge_expired(self) -> None:
        now = time.time()
        expired_request_ids = []
        for request_id, session in self._sessions.items():
            if now - session.last_event_at > self.SESSION_TTL_SECONDS:
                expired_request_ids.append(request_id)
        for request_id in expired_request_ids:
            self._sessions.pop(request_id, None)

    async def stream(self, request_id: str, user_id: int) -> AsyncIterator[str]:
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        with self._lock:
            self._purge_expired()
            self._sessions[request_id] = ProgressSession(user_id=user_id, queue=queue, loop=loop)

        try:
            yield self._format_event('ready', {'request_id': request_id, 'label': 'Progress stream connected.'})
            while True:
                try:
                    event_name, payload = await asyncio.wait_for(
                        queue.get(),
                        timeout=self.HEARTBEAT_INTERVAL_SECONDS,
                    )
                except asyncio.TimeoutError:
                    with self._lock:
                        session = self._sessions.get(request_id)
                        if session:
                            self._touch(session)
                    yield ': keep-alive\n\n'
                    continue

                yield self._format_event(event_name, payload)
                if event_name in {'complete', 'failed'}:
                    break
        finally:
            with self._lock:
                self._sessions.pop(request_id, None)

    def _dispatch(self, request_id: str, event_name: str, payload: dict) -> None:
        with self._lock:
            self._purge_expired()
            session = self._sessions.get(request_id)
            if not session:
                return
            self._touch(session)
        try:
            session.loop.call_soon_threadsafe(session.queue.put_nowait, (event_name, payload))
        except RuntimeError:
            with self._lock:
                self._sessions.pop(request_id, None)

    def emit(self, request_id: str | None, step: str, label: str) -> None:
        if not request_id:
            return
        self._dispatch(
            request_id,
            'progress',
            {
                'step': step,
                'label': label,
                'timestamp': time.time(),
            },
        )

    def complete(self, request_id: str | None, label: str = 'Done') -> None:
        if not request_id:
            return
        self._dispatch(
            request_id,
            'complete',
            {
                'step': 'complete',
                'label': label,
                'timestamp': time.time(),
            },
        )

    def fail(self, request_id: str | None, label: str = 'Request failed.') -> None:
        if not request_id:
            return
        self._dispatch(
            request_id,
            'failed',
            {
                'step': 'error',
                'label': label,
                'timestamp': time.time(),
            },
        )


progress_service = ProgressService()
