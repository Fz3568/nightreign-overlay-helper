"""Measure the steady-state cost of the running helper without a game: per-frame detection and idle wake-ups.

The real feature, HUD, region, audio and overlay code runs in-process on Qt's offscreen platform. Capture and
input are replaced by stand-ins, so the script grabs no screen, installs no keyboard / mouse hook and starts
no Steam / network helpers (p2p_latency, steam_recovery and commendation are left out).

Phases:

* ``frames``: every FrameCaptured handler is timed per plugin while frames are published like the capture
  stream does; the map recognition worker job is timed separately (it runs on its own thread).
* ``idle``: the event loop runs with no frames, once with the game "running" and once "closed", counting
  timer wake-ups per owner and the process CPU time they cost.
* ``capture``: optional real mss desktop grabs (``--capture``), the default capture backend's per-frame cost.

Usage (from the repository root)::

    QT_QPA_PLATFORM=offscreen python tools/benchmark_runtime.py --images DIR --json out.json

``--images`` takes a folder of game screenshots (any size, scaled to 2560x1440); without one, a synthetic
frame is used. Numbers depend on the machine; compare runs from the same machine only.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

with contextlib.redirect_stdout(io.StringIO()):
    import qfluentwidgets  # noqa: F401

import numpy as np  # noqa: E402
from PyQt6.QtCore import QEvent, QEventLoop, QObject, QRect, QTimer  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

REFERENCE_SIZE = (2560, 1440)
#: Real plugins loaded next to the capture / input stand-ins (no Steam, network or input hooks).
REAL_PLUGINS = (
    "region",
    "hud",
    "audio",
    "crosshair",
    "day_timer",
    "rain_timer",
    "art_timer",
    "debuff_timer",
    "hp_marker",
    "entertainment",
    "map_detect",
    "shop_guide",
)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))] if ordered else 0.0


def _summary(values: list[float]) -> dict[str, float]:
    return {
        "count": len(values),
        "mean_ms": statistics.fmean(values) if values else 0.0,
        "p95_ms": _percentile(values, 0.95),
        "max_ms": max(values) if values else 0.0,
    }


def _configure_opencv_threads() -> None:
    from nightreign_overlay.app import _configure_opencv_threads as configure

    configure()


def load_frames(directory: Path | None) -> list[QImage]:
    frames: list[QImage] = []
    if directory is not None:
        for path in sorted(directory.iterdir()):
            image = QImage(str(path))
            if not image.isNull():
                frames.append(image.scaled(*REFERENCE_SIZE).convertToFormat(QImage.Format.Format_RGB32))
    if not frames:
        image = QImage(*REFERENCE_SIZE, QImage.Format.Format_RGB32)
        rng = np.random.default_rng(0)
        image.fill(QColor(30, 30, 36))
        painter = QPainter(image)
        for _ in range(400):
            x, y = (int(v) for v in rng.integers(0, REFERENCE_SIZE[0] - 60, 2) % (2500, 1400))
            painter.fillRect(x, y, 60, 30, QColor(*(int(c) for c in rng.integers(40, 255, 3))))
        painter.end()
        frames.append(image)
    return frames


def build(frames: list[QImage]):
    """Plugin stack with stand-in capture / input; returns (manager, services, events, monitor, stub)."""
    from nightreign_overlay.core.app_config import AppConfig
    from nightreign_overlay.core.config import ConfigStore
    from nightreign_overlay.core.events import EventBus
    from nightreign_overlay.core.game_window import ForegroundPolicy, GameWindowMonitor
    from nightreign_overlay.core.i18n import Translator
    from nightreign_overlay.core.services import ServiceRegistry
    from nightreign_overlay.platforms import PlatformBackend
    from nightreign_overlay.plugin import Plugin, PluginKind, PluginManager, PluginManifest, SettingsScope
    from nightreign_overlay.plugins.capture.api import CaptureApi, FrameCaptured
    from nightreign_overlay.plugins.input.api import HotkeyApi, HotkeyBinding
    from nightreign_overlay.ui.overlay import OverlayManager

    class Backend(PlatformBackend):
        name = "benchmark"
        supports_foreground_detection = True
        supports_transparent_overlay = True

        def __init__(self) -> None:
            self.game_open = True

        def foreground_window_title(self) -> str | None:
            return "ELDEN RING NIGHTREIGN" if self.game_open else None

        def game_window_exists(self, title: str) -> bool:
            return self.game_open

    class StubCaptureService(CaptureApi):
        def __init__(self) -> None:
            self.frame: FrameCaptured | None = None
            self.streams: set[str] = set()

        def latest_frame(self):
            return self.frame

        def request_frame(self, callback: Callable) -> None:
            callback(self.frame)

        def acquire_stream(self, owner: str) -> None:
            self.streams.add(owner)

        def release_stream(self, owner: str) -> None:
            self.streams.discard(owner)

        def hdr_enabled(self) -> bool:
            return False

        def game_client_rect(self) -> QRect | None:
            return QRect(0, 0, *REFERENCE_SIZE)

        def capture_status(self) -> str:
            return "running"

        def capture_method(self) -> str | None:
            return "benchmark"

    class StubHotkeys(HotkeyApi):
        def register(self, action_id: str, default: HotkeyBinding, callback: Callable) -> None:
            pass

        def unregister(self, action_id: str) -> None:
            pass

        def binding(self, action_id: str, default: HotkeyBinding) -> HotkeyBinding:
            return default

        def set_binding(self, action_id: str, binding: HotkeyBinding) -> None:
            pass

        def subscribe_capture(self, listener) -> None:
            pass

        def unsubscribe_capture(self, listener) -> None:
            pass

    stub = StubCaptureService()

    class CaptureStub(Plugin):
        manifest = PluginManifest(
            id="capture", kind=PluginKind.INFRASTRUCTURE, settings_scope=SettingsScope.HIDDEN, order=0
        )

        def on_activate(self) -> None:
            self.ctx.provide(CaptureApi, stub)

    class InputStub(Plugin):
        manifest = PluginManifest(
            id="input", kind=PluginKind.INFRASTRUCTURE, settings_scope=SettingsScope.HIDDEN, order=1
        )

        def on_load(self) -> None:
            self.ctx.provide(HotkeyApi, StubHotkeys())

    data = Path(tempfile.mkdtemp(prefix="nroh-bench-"))
    os.environ["NROH_DATA_DIR"] = str(data)
    store = ConfigStore(data / "settings.yaml")
    config = store.bind(AppConfig, "app")
    backend = Backend()
    events = EventBus()
    services = ServiceRegistry()
    monitor = GameWindowMonitor(backend, events)
    overlays = OverlayManager(backend, config, monitor)
    for api, impl in (
        (PlatformBackend, backend),
        (AppConfig, config),
        (GameWindowMonitor, monitor),
        (ForegroundPolicy, overlays.foreground),
        (OverlayManager, overlays),
    ):
        services.register(api, impl)
    translator = Translator("zh_CN")
    manager = PluginManager(store, translator, services, events)
    manager.register(CaptureStub)
    manager.register(InputStub)
    for name in REAL_PLUGINS:
        manager.register(importlib.import_module(f"nightreign_overlay.plugins.{name}").PLUGIN)
    manager.load_all()
    manager.set_enabled("crosshair", True)
    manager.start()
    monitor._poll()
    return manager, services, events, monitor, backend, stub, FrameCaptured


def _owner(handler: Any) -> str:
    plugin = getattr(handler, "__self__", None)
    return getattr(plugin, "id", type(plugin).__name__) if plugin is not None else repr(handler)


def run_frames(manager, events, stub, frame_type, frames: list[QImage], count: int) -> dict[str, Any]:
    app = QApplication.instance()
    timings: dict[str, list[float]] = defaultdict(list)
    for subscription in events._subscriptions[frame_type]:
        original = subscription.handler
        name = _owner(original)

        def timed(event, original=original, name=name):
            start = time.perf_counter()
            original(event)
            timings[name].append((time.perf_counter() - start) * 1000)

        subscription.handler = timed

    # Record the shop menu from the first frame so the shop guide matches like a configured install.
    shop = manager.get("shop_guide")
    if shop is not None and shop.plugin is not None:
        stub.frame = frame_type(frames[0], time.monotonic())
        shop.plugin.record_template()

    map_plugin = manager.get("map_detect").plugin
    worker_ms: list[float] = []
    worker_lock = threading.Lock()
    original_run = map_plugin._run_job

    def timed_job(job):
        start = time.perf_counter()
        try:
            return original_run(job)
        finally:
            with worker_lock:
                worker_ms.append((time.perf_counter() - start) * 1000)

    map_plugin._run_job = timed_job

    total: list[float] = []
    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    for index in range(count):
        frame = frame_type(frames[index % len(frames)], time.monotonic())
        stub.frame = frame
        start = time.perf_counter()
        events.publish(frame)
        total.append((time.perf_counter() - start) * 1000)
        # Let queued results (map worker, overlays) land, like the 250 ms capture cadence does.
        deadline = time.perf_counter() + 0.25
        while time.perf_counter() < deadline:
            app.processEvents()
            if not map_plugin._busy:
                break
            time.sleep(0.002)
    wall = time.perf_counter() - wall_start
    cpu = time.process_time() - cpu_start
    return {
        "frames": count,
        "gui_thread_total": _summary(total),
        "per_plugin": {name: _summary(values) for name, values in sorted(timings.items())},
        "map_worker_job": _summary(worker_ms),
        "process_cpu_s": cpu,
        "wall_s": wall,
    }


class _TimerCounter(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.counts: Counter[str] = Counter()

    def eventFilter(self, receiver: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Timer:
            owner = receiver.parent() if receiver.parent() is not None else receiver
            self.counts[type(owner).__name__] += 1
        return False


def run_idle(seconds: float) -> dict[str, Any]:
    app = QApplication.instance()
    counter = _TimerCounter()
    app.installEventFilter(counter)
    cpu_start = time.process_time()
    loop = QEventLoop()
    QTimer.singleShot(round(seconds * 1000), loop.quit)
    loop.exec()
    cpu = time.process_time() - cpu_start
    app.removeEventFilter(counter)
    wakeups = sum(counter.counts.values())
    return {
        "seconds": seconds,
        "process_cpu_s": cpu,
        "cpu_percent_of_one_core": 100 * cpu / seconds,
        "timer_wakeups_per_s": wakeups / seconds,
        "by_owner_per_s": {name: n / seconds for name, n in counter.counts.most_common()},
    }


def run_capture(count: int) -> dict[str, Any]:
    import mss

    from nightreign_overlay.plugins.capture.api import crop_rgb, make_frame

    timings: list[float] = []
    crops: list[float] = []
    factory = getattr(mss, "MSS", None) or mss.mss
    with factory() as sct:
        monitor = sct.monitors[1]
        for _ in range(count):
            start = time.perf_counter()
            shot = sct.grab(monitor)
            image = QImage(
                shot.bgra, shot.width, shot.height, shot.width * 4, QImage.Format.Format_RGB32
            ).copy()
            frame = make_frame(image)
            timings.append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            crop_rgb(frame.image, QRect(1454 * shot.width // 2560, 228, 990, 990))
            crops.append((time.perf_counter() - start) * 1000)
    return {
        "monitor": f"{monitor['width']}x{monitor['height']}",
        "grab_and_frame": _summary(timings),
        "map_crop": _summary(crops),
    }


def print_report(result: dict[str, Any]) -> None:
    frames = result["frames"]
    print(f"\n== Per-frame (GUI thread), {frames['frames']} frames")
    total = frames["gui_thread_total"]
    print(f"{'all handlers':<16} mean {total['mean_ms']:7.2f} ms   p95 {total['p95_ms']:7.2f} ms")
    for name, stats in sorted(frames["per_plugin"].items(), key=lambda item: -item[1]["mean_ms"]):
        print(f"{name:<16} mean {stats['mean_ms']:7.2f} ms   p95 {stats['p95_ms']:7.2f} ms")
    worker = frames["map_worker_job"]
    print(
        f"{'map worker job':<16} mean {worker['mean_ms']:7.2f} ms   p95 {worker['p95_ms']:7.2f} ms"
        f"  ({worker['count']} jobs)"
    )
    print(f"process CPU {frames['process_cpu_s']:.2f} s over {frames['wall_s']:.2f} s wall")
    for key in ("idle_game_running", "idle_game_closed"):
        idle = result[key]
        print(
            f"\n== {key}: {idle['cpu_percent_of_one_core']:.2f}% of one core, "
            f"{idle['timer_wakeups_per_s']:.1f} timer wake-ups/s"
        )
        for name, rate in list(idle["by_owner_per_s"].items())[:12]:
            print(f"  {name:<28} {rate:6.1f}/s")
    if "capture" in result:
        capture = result["capture"]
        grab = capture["grab_and_frame"]["mean_ms"]
        crop = capture["map_crop"]["mean_ms"]
        print(f"\n== mss capture {capture['monitor']}: grab+frame {grab:.2f} ms, map crop {crop:.2f} ms")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--images", type=Path, help="folder of game screenshots used as frames")
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--idle", type=float, default=10.0, help="seconds per idle phase")
    parser.add_argument("--capture", type=int, default=0, help="number of real mss grabs to time (0: skip)")
    parser.add_argument("--json", type=Path, help="write the full result here")
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    _configure_opencv_threads()  # the same process-wide cap as the app
    frames = load_frames(args.images)
    manager, _services, events, monitor, backend, stub, frame_type = build(frames)
    result: dict[str, Any] = {
        "frame_size": f"{frames[0].width()}x{frames[0].height()}",
        "images": len(frames),
    }
    result["frames"] = run_frames(manager, events, stub, frame_type, frames, args.frames)
    result["idle_game_running"] = run_idle(args.idle)
    backend.game_open = False
    monitor._poll()
    result["idle_game_closed"] = run_idle(args.idle)
    if args.capture:
        result["capture"] = run_capture(args.capture)
    manager.shutdown()
    app.processEvents()
    print_report(result)
    if args.json:
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
