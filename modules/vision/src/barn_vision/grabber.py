"""Frame grabber: ffmpeg decodes a stream or a file into raw RGB frames at a fixed rate.

    RTSP (go2rtc sub-stream)  or  a video file looped as a fake camera
        -> ffmpeg -vf fps=N,scale=WxH -> rgb24 on a pipe -> one `Frame` per read

If ffmpeg exits (stream dropped, camera rebooted) the grabber waits 1 s doubling to 30 s and
starts it again. The frame timestamp is the time the frame was read, not decoded: close enough
at 1 to 5 fps, and honest about it.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

from barn_contracts.model_adapter import Frame

log = logging.getLogger("barn_vision")


def ffmpeg_bin() -> str | None:
    return shutil.which("ffmpeg")


def build_command(
    ffmpeg: str, url: str, fps: float, width: int, height: int, *, loop: bool
) -> list[str]:
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if url.startswith("rtsp://"):
        cmd += ["-rtsp_transport", "tcp", "-timeout", "5000000"]
    elif loop:
        cmd += ["-stream_loop", "-1", "-re"]  # a file plays at real time, forever
    cmd += ["-i", url, "-an", "-vf", f"fps={fps},scale={width}:{height}"]
    return [*cmd, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]


class FfmpegGrabber:
    def __init__(
        self,
        *,
        cam_id: str,
        url: str,
        fps: float,
        width: int,
        height: int,
        loop: bool = False,
        source: str = "real",
        sleep: Callable[[float], None] = time.sleep,
        once: bool = False,
    ) -> None:
        self.cam_id, self.url, self.fps = cam_id, url, fps
        self.width, self.height, self.loop, self.source = width, height, loop, source
        self._sleep, self._once = sleep, once
        self.frame_seq = 0
        self.restarts = 0
        self._proc: subprocess.Popen[bytes] | None = None
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()

    def frames(self) -> Iterator[Frame]:
        ffmpeg = ffmpeg_bin()
        if ffmpeg is None:
            raise RuntimeError("ffmpeg not found")
        size = self.width * self.height * 3
        delay = 1.0
        while not self._stopped:
            cmd = build_command(ffmpeg, self.url, self.fps, self.width, self.height, loop=self.loop)
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            got = 0
            assert self._proc.stdout is not None
            while not self._stopped:
                data = self._proc.stdout.read(size)
                if len(data) < size:
                    break
                got += 1
                delay = 1.0
                yield Frame(
                    cam_id=self.cam_id,
                    frame_seq=self.frame_seq,
                    ts=datetime.now(UTC),
                    width=self.width,
                    height=self.height,
                    format="rgb",
                    data=data,
                    source=self.source,  # type: ignore[arg-type]
                )
                self.frame_seq += 1
            self._proc.wait()
            if self._stopped or self._once:
                return
            err = (
                self._proc.stderr.read().decode(errors="replace").strip()
                if self._proc.stderr
                else ""
            )
            log.warning(
                "camera %s: ffmpeg ended (%s); retry in %.0f s", self.cam_id, err[:120], delay
            )
            self.restarts += 1
            self._sleep(delay)
            delay = 1.0 if got else min(delay * 2, 30.0)
