from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass

from sentinelgate.services.router.contracts import UpstreamProtocolError


@dataclass(frozen=True)
class SSEEvent:
    data: str
    event: str | None


async def iter_sse(
    source: AsyncIterable[bytes],
    *,
    byte_limit: int = 2 * 1024 * 1024,
    event_limit: int = 192 * 1024,
) -> AsyncIterator[SSEEvent]:
    """Decode complete SSE records independent of network and UTF-8 boundaries."""
    received = 0
    line = bytearray()
    data: list[str] = []
    event: str | None = None
    record_size = 0
    last_cr = False
    first = True
    async for chunk in source:
        received += len(chunk)
        if received > byte_limit:
            raise UpstreamProtocolError("Provider stream exceeded its byte limit.")
        for byte in chunk:
            if last_cr and byte == 10:
                last_cr = False
                continue
            last_cr = byte == 13
            record_size += 1
            if record_size > event_limit:
                raise UpstreamProtocolError("Provider event exceeded its byte limit.")
            if byte not in (10, 13):
                line.append(byte)
                continue
            try:
                field = line.decode("utf-8-sig" if first else "utf-8")
            except UnicodeDecodeError:
                raise UpstreamProtocolError("Provider sent invalid UTF-8.") from None
            first = False
            line.clear()
            if not field:
                if data:
                    yield SSEEvent("\n".join(data), event)
                data.clear()
                event = None
                record_size = 0
                continue
            name, _, value = field.partition(":")
            value = value.removeprefix(" ")
            if name == "data":
                data.append(value)
            elif name == "event":
                event = value
    if line or data:
        raise UpstreamProtocolError("Provider stream ended partway through an event.")
