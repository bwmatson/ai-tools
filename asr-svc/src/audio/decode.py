"""Any decodable audio file to 16 kHz mono PCM16, through an `ffmpeg`
subprocess, streamed in bounded chunks."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from .frames import SAMPLE_RATE


class DecodeError(Exception):
    """The decoder could not read the audio."""


async def decode_pcm(path: Path, *, chunk_bytes: int) -> AsyncIterator[bytes]:
    """Yield 16 kHz mono PCM16 in chunks of at most `chunk_bytes`; raises
    `DecodeError` while iterating when the file is not decodable audio."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
        "-vn", "-f", "s16le", "-acodec", "pcm_s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1",
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    assert proc.stdout is not None and proc.stderr is not None
    stderr = asyncio.create_task(proc.stderr.read())
    try:
        while chunk := await proc.stdout.read(chunk_bytes):
            yield chunk
        returncode = await proc.wait()
        message = (await stderr).decode(errors="replace").strip()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        stderr.cancel()
    if returncode != 0:
        raise DecodeError(message or f"ffmpeg exited with {returncode}")
