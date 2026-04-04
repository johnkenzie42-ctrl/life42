
# ephemeris.py

# Reads your EPH.bin as 144-byte records = 36 float32 LE each.

# Layout (float indices):

#  0: YYYYMM   (e.g., 190001)

#  1: DD       (1..31)

#  2-4:   Sun      (RA, Dec, Dist)

#  5-8:   Mercury  (RA, Dec, Dist, PhaseShift)

#  9-12:  Venus    (RA, Dec, Dist, PhaseShift)

# 13-16:  Moon     (RA, Dec, Dist, PhaseShift)

# 17-20:  Mars     (RA, Dec, Dist, PhaseShift)

# 21-23:  Jupiter  (RA, Dec, Dist)

# 24-26:  Saturn   (RA, Dec, Dist)

# 27-29:  Uranus   (RA, Dec, Dist)

# 30-32:  Neptune  (RA, Dec, Dist)

# 33-35:  Pluto    (RA, Dec, Dist)



from __future__ import annotations



import mmap

import os

import struct

from dataclasses import dataclass

from typing import Dict, Optional, Tuple, Union





REC_BYTES = 144

NFLOATS = 36

_UNPACK = struct.Struct("<36f").unpack  # little-endian 36 float32





@dataclass(frozen=True)

class BodyState:

    ra: float      # degrees (0..360 typically)

    dec: float     # degrees (-90..+90)

    dist: float    # AU or whatever your file uses

    phase: Optional[float] = None  # phase-shift (inner planets only)

    waxing: Optional[bool] = None





def _wrap_deg(a: float) -> float:

    # keep in [0, 360)

    a = a % 360.0

    return a





def _lerp(a: float, b: float, t: float) -> float:

    return a + (b - a) * t





def _lerp_angle_deg(a: float, b: float, t: float) -> float:

    """

    Interpolate angles in degrees along the shortest arc.

    Works well for RA wrap-around at 0/360.

    """

    a = _wrap_deg(a)

    b = _wrap_deg(b)

    d = (b - a) % 360.0

    if d > 180.0:

        d -= 360.0

    return _wrap_deg(a + d * t)





class Ephemeris:

    """

    Always-alive ephemeris reader.

    - memory-maps the file once

    - reads two adjacent days and interpolates by fraction-of-day

    - wraps day indices so you're never out of bounds

    """



    # Index map: (start_index, has_phase)

    _MAP = {

        "sun":     (2,  False),

        "mercury": (5,  True),

        "venus":   (9,  True),

        "moon":    (13, True),

        "mars":    (17, True),

        "jupiter": (21, False),

        "saturn":  (24, False),

        "uranus":  (27, False),

        "neptune": (30, False),

        "pluto":   (33, False),

    }



    def __init__(self, path: str):

        self.path = path

        self._fh = open(path, "rb")

        self._mm = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)



        size = os.fstat(self._fh.fileno()).st_size

        if size % REC_BYTES != 0:

            raise ValueError(f"File size {size} not divisible by record size {REC_BYTES}.")

        self.n_days = size // REC_BYTES



        # Tiny cache for last two records read (helps scrubbing)

        self._cache_idx0: Optional[int] = None

        self._cache_vals0: Optional[Tuple[float, ...]] = None

        self._cache_idx1: Optional[int] = None

        self._cache_vals1: Optional[Tuple[float, ...]] = None



    def close(self) -> None:

        try:

            self._mm.close()

        finally:

            self._fh.close()



    def __enter__(self) -> "Ephemeris":

        return self



    def __exit__(self, exc_type, exc, tb) -> None:

        self.close()



    def _wrap_day(self, day_idx: int) -> int:

        return day_idx % self.n_days



    def _read_record(self, day_idx: int) -> Tuple[float, ...]:

        day_idx = self._wrap_day(day_idx)



        if self._cache_idx0 == day_idx and self._cache_vals0 is not None:

            return self._cache_vals0

        if self._cache_idx1 == day_idx and self._cache_vals1 is not None:

            return self._cache_vals1



        off = day_idx * REC_BYTES

        blob = self._mm[off:off + REC_BYTES]

        vals = _UNPACK(blob)



        # rotate cache (simple)

        self._cache_idx1, self._cache_vals1 = self._cache_idx0, self._cache_vals0

        self._cache_idx0, self._cache_vals0 = day_idx, vals

        return vals



    @staticmethod

    def step_days(seek: int, step_days: int) -> int:

        """Pure mechanical stepping helper (month=30, year=365, decade=3650 if you want)."""

        return seek + step_days



    def get_day_display(self, day_idx: int) -> Tuple[int, int]:

        """

        Returns (yyyymm, dd) from the file for display on the main screen.

        """

        vals = self._read_record(day_idx)

        return int(vals[0]), int(vals[1])



    def get_positions(

        self,

        day_idx: int,

        day_fraction: float = 0.0,

        *,

        clamp_fraction: bool = True,

    ) -> Dict[str, BodyState]:

        """

        day_idx: 0..n_days-1 (wrapped automatically)

        day_fraction: 0..1 where 0 = midnight at day_idx, 1 = next midnight

        Returns dict body -> BodyState (interpolated).

        """

        if clamp_fraction:

            if day_fraction < 0.0:

                day_fraction = 0.0

            elif day_fraction > 1.0:

                day_fraction = 1.0



        v0 = self._read_record(day_idx)

        v1 = self._read_record(day_idx + 1)



        out: Dict[str, BodyState] = {}



        for body, (start, has_phase) in self._MAP.items():

            ra0, dec0, dist0 = v0[start], v0[start + 1], v0[start + 2]

            ra1, dec1, dist1 = v1[start], v1[start + 1], v1[start + 2]



            ra = _lerp_angle_deg(ra0, ra1, day_fraction)

            dec = _lerp(dec0, dec1, day_fraction)

            dist = _lerp(dist0, dist1, day_fraction)



            if has_phase:

                ph0 = v0[start + 3]

                ph1 = v1[start + 3]

                phase = _lerp(ph0, ph1, day_fraction)
                waxing = ph1 > ph0

                out[body] = BodyState(ra=ra, dec=dec, dist=dist, phase=phase, waxing=waxing)

            else:

                out[body] = BodyState(ra=ra, dec=dec, dist=dist)



        return out





        

