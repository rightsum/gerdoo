"""Head camera for real video: the Brio's own MJPEG frames, passed through untouched (no decode, no re-encode;
robot-face/camera.py measured 0.5 % CPU on the Jetson for this), each stamped with its capture time."""
from __future__ import annotations

import glob
import os
import threading
import time
import urllib.request
from typing import Protocol


class CameraSource(Protocol):
    def read(self) -> tuple[float, bytes] | None: ...


class LatestFrame:
    """Single-slot mailbox: a newer frame replaces an older one that was never taken."""

    def __init__(self):
        self._lock = threading.Lock()
        self._item: tuple[float, bytes] | None = None

    def put(self, t: float, jpeg: bytes) -> None:
        with self._lock:
            self._item = (t, jpeg)

    def take(self) -> tuple[float, bytes] | None:
        with self._lock:
            item, self._item = self._item, None
            return item


class FakeCameraSource:
    """Hands out (capture time, jpeg) pairs once each, when the caller's clock passes them (tests)."""

    def __init__(self, frames):
        self.frames = list(frames)

    def read(self, now: float | None = None) -> tuple[float, bytes] | None:
        if self.frames and (now is None or now >= self.frames[0][0]):
            return self.frames.pop(0)
        return None


def find_brio(by_id_dir: str = "/dev/v4l/by-id") -> str | None:
    env = os.environ.get("ROBOT_CAMERA_DEVICE")
    if env:
        return env
    hits = sorted(glob.glob(os.path.join(by_id_dir, "usb-046d_Brio*-video-index0")))
    return hits[0] if hits else None


# The OV9281s share a serial number, so only the USB port path tells them apart (robot-face/camera.py, log 027).
ARM_LEFT_DEVICE = os.environ.get("ROBOT_ARM_CAMERA_LEFT",
                                 "/dev/v4l/by-path/platform-3610000.usb-usb-0:2.2.1:1.0-video-index0")
ARM_RIGHT_DEVICE = os.environ.get("ROBOT_ARM_CAMERA_RIGHT",
                                  "/dev/v4l/by-path/platform-3610000.usb-usb-0:2.2.4:1.0-video-index0")


def release_from_panel(base: str = "http://127.0.0.1:8080") -> None:
    """The control panel's camera owns the device while its page is open: ask it to let go (best effort)."""
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/api/camera/stop", method="POST", data=b""), timeout=1)
    except Exception:
        pass


class V4L2MjpegSource:
    """OpenCV on V4L2 with CONVERT_RGB off: each grab is the camera's JPEG as bytes. A thread keeps the newest."""

    def __init__(self, device: str, size=(1280, 720), fps: int = 30):
        import cv2  # on the Jetson only

        self.cv2 = cv2
        self.cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        self.box = LatestFrame()
        self.running = self.cap.isOpened()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        if self.running:
            self.thread.start()

    def _loop(self) -> None:
        while self.running:
            ok, buf = self.cap.read()
            t = time.monotonic()
            if ok and buf is not None and buf.size > 2:
                self.box.put(t, buf.tobytes())

    def read(self, now: float | None = None) -> tuple[float, bytes] | None:
        return self.box.take()

    def close(self) -> None:
        self.running = False
        self.cap.release()
