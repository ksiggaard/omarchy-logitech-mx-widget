# SPDX-License-Identifier: GPL-3.0-or-later
"""Gesture recognition for buttons diverted with RAW_XY.

Adapted from logi-tune-linux (GPL-3.0-or-later). Its thresholds were measured
on an MX Master 4: an ordinary click can shove the pointer up to 98 sensor
units in a single sample, while a real drag moves 700-1500 units over dozens
of samples. A drag therefore needs both distance and continuity.
"""

from __future__ import annotations

import enum
import time
from dataclasses import dataclass
from typing import Callable, Iterable


class Gesture(enum.Enum):
    TAP = "tap"
    DOUBLE_TAP = "double_tap"
    HOLD = "hold"
    DRAG_UP = "drag_up"
    DRAG_DOWN = "drag_down"
    DRAG_LEFT = "drag_left"
    DRAG_RIGHT = "drag_right"

    @property
    def config_key(self) -> str:
        """Key used in config.json: up, down, left, right, tap, hold."""
        return self.value.removeprefix("drag_")


#: Which gesture a dominant axis represents. Positive X is right and positive
#: Y is down, matching HID++ RAW_XY's signed 16-bit movement fields.
_DRAG_BY_AXIS = {
    ("x", True): Gesture.DRAG_RIGHT,
    ("x", False): Gesture.DRAG_LEFT,
    ("y", True): Gesture.DRAG_DOWN,
    ("y", False): Gesture.DRAG_UP,
}


class Feedback(enum.Enum):
    CROSSED = "crossed"
    CONFIRMED = "confirmed"


@dataclass(frozen=True)
class GestureThresholds:
    drag_units: int = 200
    drag_samples: int = 3
    hold_ms: int = 500
    double_tap_ms: int = 400

    def __post_init__(self) -> None:
        if self.drag_units <= 0 or self.drag_samples <= 0:
            raise ValueError("gesture drag thresholds must be positive")
        if self.hold_ms <= 0 or self.double_tap_ms <= 0:
            raise ValueError("gesture timing thresholds must be positive")


@dataclass
class _Press:
    cid: int
    started: float
    dx: int = 0
    dy: int = 0
    samples: int = 0
    committed: Gesture | None = None
    side: Gesture | None = None

    def accumulate(self, dx: int, dy: int) -> None:
        self.dx += dx
        self.dy += dy
        self.samples += 1

    def elapsed_ms(self, now: float) -> float:
        return (now - self.started) * 1000

    @property
    def distance_squared(self) -> int:
        return self.dx * self.dx + self.dy * self.dy

    def drag_gesture(self) -> Gesture:
        if abs(self.dx) >= abs(self.dy):
            return _DRAG_BY_AXIS[("x", self.dx > 0)]
        return _DRAG_BY_AXIS[("y", self.dy > 0)]


@dataclass(frozen=True)
class Recognized:
    cid: int
    gesture: Gesture


class GestureRecognizer:
    """Turns press / raw movement / release / time into gestures."""

    def __init__(
        self,
        thresholds: GestureThresholds | None = None,
        *,
        bound: Callable[[int], Iterable[Gesture]] | None = None,
        feedback: Callable[[Feedback, Gesture], None] | None = None,
    ) -> None:
        self.thresholds = thresholds or GestureThresholds()
        self._bound = bound or (lambda cid: Gesture)
        self._feedback = feedback
        self._active: dict[int, _Press] = {}
        self._pending_tap: dict[int, float] = {}

    @property
    def active(self) -> bool:
        """True while at least one gesture button is held down."""
        return bool(self._active)

    def press(self, cid: int, now: float | None = None) -> list[Recognized]:
        now = time.monotonic() if now is None else now
        self._active[cid] = _Press(cid=cid, started=now)
        return []

    def movement(self, dx: int, dy: int, now: float | None = None) -> list[Recognized]:
        now = time.monotonic() if now is None else now
        for press in self._active.values():
            press.accumulate(dx, dy)
            if press.committed is Gesture.HOLD:
                continue
            # With no drag direction mapped, movement must not turn a click
            # into an unmapped drag (which would swallow the tap).
            if not self._has_drag_bindings(press.cid):
                continue
            new_side = press.drag_gesture() if self._is_drag(press) else None
            if new_side is not press.side:
                press.side = new_side
                if new_side is not None:
                    self._notify(Feedback.CROSSED, new_side)
        return []

    def preview(self, cid: int) -> Gesture | None:
        """The gesture this held button would report if released now.

        The on-screen guide highlights exactly this gesture and the indicator
        moves with the pointer; a direction can change or return to the centre
        while the button stays held, and releasing runs whatever is highlighted
        at that moment.
        """
        press = self._active.get(cid)
        if press is None:
            return None
        if press.committed is Gesture.HOLD:
            return Gesture.HOLD
        if not self._has_drag_bindings(cid) or not self._is_drag(press):
            return None
        return press.drag_gesture()

    def position(self, cid: int) -> tuple[float, float]:
        """Normalized drag offset for the guide indicator (1 == threshold)."""
        press = self._active.get(cid)
        if press is None or press.committed is Gesture.HOLD:
            return (0.0, 0.0)
        limit = max(1, self.thresholds.drag_units)
        return (press.dx / limit, press.dy / limit)

    def release(self, cid: int, now: float | None = None) -> list[Recognized]:
        now = time.monotonic() if now is None else now
        press = self._active.pop(cid, None)
        if press is None:
            return []
        if press.committed is Gesture.HOLD:
            return []
        bound = self._bound_set(cid)
        if self._has_drag_bindings(cid) and self._is_drag(press):
            return self._emit(cid, press.drag_gesture())
        if press.elapsed_ms(now) >= self.thresholds.hold_ms and Gesture.HOLD in bound:
            return self._emit(cid, Gesture.HOLD)
        # An unmapped hold is just a tap; do not swallow the press.
        return self._tap(cid, now)

    def tick(self, now: float | None = None) -> list[Recognized]:
        now = time.monotonic() if now is None else now
        out: list[Recognized] = []

        for cid, press in self._active.items():
            if (
                press.committed is None
                and press.elapsed_ms(now) >= self.thresholds.hold_ms
                and Gesture.HOLD in self._bound_set(cid)
                and not (self._has_drag_bindings(cid) and self._is_drag(press))
            ):
                press.committed = Gesture.HOLD
                out.extend(self._emit(cid, Gesture.HOLD))

        for cid, when in list(self._pending_tap.items()):
            if (now - when) * 1000 >= self.thresholds.double_tap_ms:
                del self._pending_tap[cid]
                out.extend(self._emit(cid, Gesture.TAP))

        return out

    def next_deadline(self, now: float | None = None) -> float | None:
        """How many seconds until tick() has work to do, or None."""
        now = time.monotonic() if now is None else now
        deadlines: list[float] = []
        for press in self._active.values():
            if press.committed is None and Gesture.HOLD in self._bound_set(press.cid):
                remaining = self.thresholds.hold_ms / 1000 - (now - press.started)
                deadlines.append(max(0.0, remaining))
        for when in self._pending_tap.values():
            remaining = self.thresholds.double_tap_ms / 1000 - (now - when)
            deadlines.append(max(0.0, remaining))
        return min(deadlines) if deadlines else None

    def reset(self) -> None:
        self._active.clear()
        self._pending_tap.clear()

    def _bound_set(self, cid: int) -> set[Gesture]:
        try:
            return set(self._bound(cid))
        except Exception:  # noqa: BLE001 - a bad callback must not break input
            return set(Gesture)

    def _has_drag_bindings(self, cid: int) -> bool:
        bound = self._bound_set(cid)
        return any(
            gesture in bound
            for gesture in (Gesture.DRAG_UP, Gesture.DRAG_DOWN, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT)
        )

    def _is_drag(self, press: _Press) -> bool:
        limit = self.thresholds.drag_units
        return (
            press.distance_squared >= limit * limit
            and press.samples >= self.thresholds.drag_samples
        )

    def _tap(self, cid: int, now: float) -> list[Recognized]:
        previous = self._pending_tap.pop(cid, None)
        if previous is not None and (now - previous) * 1000 < self.thresholds.double_tap_ms:
            return self._emit(cid, Gesture.DOUBLE_TAP)
        if Gesture.DOUBLE_TAP not in self._bound(cid):
            # Nothing is bound to double tap, so do not make tap wait.
            return self._emit(cid, Gesture.TAP)
        self._pending_tap[cid] = now
        return []

    def _emit(self, cid: int, gesture: Gesture) -> list[Recognized]:
        self._notify(Feedback.CONFIRMED, gesture)
        return [Recognized(cid=cid, gesture=gesture)]

    def _notify(self, kind: Feedback, gesture: Gesture) -> None:
        if self._feedback is None:
            return
        try:
            self._feedback(kind, gesture)
        except Exception:  # noqa: BLE001 - haptics are optional feedback
            pass
