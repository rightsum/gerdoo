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
# 2026-12-10: measured swapped (log 078): hub port 2.2.4 is the left arm's, 2.2.1 the right's. Kept equal to
# robot-face/camera.py by test_wrist_camera_ports_match_robot_face.
ARM_LEFT_DEVICE = os.environ.get("ROBOT_ARM_CAMERA_LEFT",
                                 "/dev/v4l/by-path/platform-3610000.usb-usb-0:2.2.4:1.0-video-index0")
ARM_RIGHT_DEVICE = os.environ.get("ROBOT_ARM_CAMERA_RIGHT",
                                  "/dev/v4l/by-path/platform-3610000.usb-usb-0:2.2.1:1.0-video-index0")


def release_from_panel(base: str = "http://127.0.0.1:8080") -> None:
    """The control panel's camera owns the device while its page is open: ask it to let go (best effort)."""
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/api/camera/stop", method="POST", data=b""), timeout=1)
    except Exception:
        pass


def hw_jpeg_pipeline(device: str, size: tuple[int, int], fps: int, quality: int) -> str:
    """GStreamer: the camera's MJPEG decoded and re-encoded at `quality` on the Jetson's hardware (NVDEC + NVJPG).
    The Brio's own 1080p JPEGs ran ~710 KB at night (2026-12-08), which held the Quest to ~6 fps; re-encoded at 75
    they are ~150 KB, for ~22 % of one core. nvvidconv converts the decoder's 4:2:2 for nvjpegenc, which refuses it."""
    w, h = size
    return (f"v4l2src device={device} ! image/jpeg,width={w},height={h},framerate={fps}/1 ! jpegparse ! "
            f"nvv4l2decoder mjpeg=1 ! nvvidconv ! video/x-raw(memory:NVMM),format=I420 ! "
            f"nvjpegenc quality={quality} ! appsink drop=true max-buffers=1 sync=false")


def open_with_fallback(primary, fallback):
    """`primary()` if it opens, else `fallback()`: a missing hardware encoder costs frame size, never the picture."""
    cap = primary()
    if cap is not None and cap.isOpened():
        return cap
    if cap is not None:
        cap.release()
    print("teleopd: hardware JPEG pipeline did not open; head camera frames go out as the camera made them")
    return fallback()


class V4L2MjpegSource:
    """OpenCV on V4L2 with CONVERT_RGB off: each grab is the camera's JPEG as bytes. A thread keeps the newest.
    With `quality` (1-100) the frames are re-encoded on the Jetson's hardware first (hw_jpeg_pipeline).
    A failed read sleeps 50 ms (never a hot loop); after 30 in a row (unplugged?) the device is reopened every 1 s."""

    FAIL_SLEEP_S, REOPEN_AFTER, REOPEN_SLEEP_S = 0.05, 30, 1.0

    def __init__(self, device: str, size=(1280, 720), fps: int = 30, opener=None, sleep=time.sleep,
                 start: bool = True, quality: int = 0):
        self.device, self.size, self.fps, self.quality = device, size, fps, quality
        self.opener = opener or self._default_opener()
        self.sleep = sleep
        self.box = LatestFrame()
        self.cap = self.opener()
        self.fails = 0
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        if start:
            self.thread.start()

    def _default_opener(self):
        return self._open_reencoded if self.quality else self._open_cv2

    def _open_reencoded(self):
        import cv2  # on the Jetson only
        pipeline = hw_jpeg_pipeline(self.device, self.size, self.fps, self.quality)
        return open_with_fallback(lambda: cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER), self._open_cv2)

    def _open_cv2(self):
        import cv2  # on the Jetson only
        cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.size[0])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.size[1])
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        return cap

    def step(self) -> None:
        """One grab (the thread's loop body)."""
        if self.cap is None or not self.cap.isOpened() or self.fails >= self.REOPEN_AFTER:
            if self.cap is not None:
                self.cap.release()
            self.sleep(self.REOPEN_SLEEP_S)
            try:
                self.cap = self.opener()
            except Exception:
                self.cap = None
            self.fails = 0
            return
        ok, buf = self.cap.read()
        if ok and buf is not None and buf.size > 2:
            self.fails = 0
            self.box.put(time.monotonic(), buf.tobytes())
        else:
            self.fails += 1
            self.sleep(self.FAIL_SLEEP_S)

    def _loop(self) -> None:
        while self.running:
            self.step()

    def read(self, now: float | None = None) -> tuple[float, bytes] | None:
        return self.box.take()

    def close(self) -> None:
        self.running = False
        if self.cap is not None:
            self.cap.release()
