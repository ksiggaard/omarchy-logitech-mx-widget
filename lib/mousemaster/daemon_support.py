# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers shared by the daemon and its device sessions."""

from __future__ import annotations


class DetentCounter:
    """Accumulate diverted thumb-wheel units into whole detents."""

    def __init__(self, units_per_detent: int = 1) -> None:
        self.units_per_detent = max(1, int(units_per_detent))
        self._remainder = 0

    def feed(self, delta: int) -> int:
        self._remainder += delta
        detents = int(self._remainder / self.units_per_detent)
        self._remainder -= detents * self.units_per_detent
        return detents

    def reset(self) -> None:
        self._remainder = 0
