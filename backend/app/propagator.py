"""
Propagates every tracked object forward in time using the SGP4/SDP4
model, so we know where each object will be at every timestep in the
forecast window.

We deliberately keep this module dumb and numeric: it takes TLEs in,
returns arrays of (time, position, velocity) out. No screening or
scoring logic lives here.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, NamedTuple, Optional, Tuple

import numpy as np

from .models import TLERecord


class PropagatedObject(NamedTuple):
    record: TLERecord
    # Shape (n_steps,) - seconds since propagation start.
    t_offsets: np.ndarray
    # Shape (n_steps, 3) - TEME frame, kilometers.
    positions_km: np.ndarray
    # Shape (n_steps, 3) - TEME frame, km/s.
    velocities_kmps: np.ndarray


def _time_grid(start: datetime, window_hours: float, step_seconds: float) -> List[datetime]:
    n_steps = int((window_hours * 3600) // step_seconds) + 1
    return [start + timedelta(seconds=i * step_seconds) for i in range(n_steps)]


def propagate_object(
    record: TLERecord,
    start: datetime,
    window_hours: float,
    step_seconds: float,
) -> PropagatedObject:
    """Propagate a single TLE across the forecast window."""
    # Imported lazily so modules that only need the PropagatedObject
    # container (e.g. conjunction screening tests) don't require the
    # sgp4 package to be installed just to import this module.
    from sgp4.api import Satrec, jday

    satellite = Satrec.twoline2rv(record.line1, record.line2)

    times = _time_grid(start, window_hours, step_seconds)
    n = len(times)

    jd_arr = np.empty((n,), dtype=np.float64)
    fr_arr = np.empty((n,), dtype=np.float64)
    t_offsets = np.arange(n, dtype=np.float64) * float(step_seconds)

    for i, t in enumerate(times):
        jd_arr[i], fr_arr[i] = jday(
            t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6
        )

    errors, positions, velocities = satellite.sgp4_array(jd_arr, fr_arr)
    positions = np.asarray(positions, dtype=np.float64)
    velocities = np.asarray(velocities, dtype=np.float64)
    bad = np.asarray(errors) != 0
    if np.any(bad):
        positions[bad] = np.nan
        velocities[bad] = np.nan

    return PropagatedObject(
        record=record,
        t_offsets=t_offsets,
        positions_km=positions,
        velocities_kmps=velocities,
    )


def build_satrec(record: TLERecord):
    """Parse a TLE record into an initialized sgp4.api.Satrec instance."""
    from sgp4.api import Satrec

    return Satrec.twoline2rv(record.line1, record.line2)


def propagate_at_offset(
    record: TLERecord,
    start: datetime,
    t_offset_seconds: float,
    satrec=None,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """
    Evaluate SGP4 position (km) and velocity (km/s) in TEME frame at an
    arbitrary continuous time offset from `start`. Accepts an optional
    pre-built `satrec` to avoid repeated TLE parsing during TCA refinement.
    """
    try:
        from sgp4.api import jday

        satellite = satrec if satrec is not None else build_satrec(record)
        t = start + timedelta(seconds=float(t_offset_seconds))
        jd, fr = jday(
            t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6
        )
        error_code, position, velocity = satellite.sgp4(jd, fr)
        if error_code != 0:
            return None
        return np.asarray(position, dtype=np.float64), np.asarray(velocity, dtype=np.float64)
    except Exception:
        return None


def propagate_all(
    records: List[TLERecord],
    start: datetime | None = None,
    window_hours: float = 72.0,
    step_seconds: float = 60.0,
) -> Dict[str, PropagatedObject]:
    """
    Propagate every record in `records` across the same time grid.

    Returns a dict keyed by NORAD ID so the conjunction screener can pair
    objects up cheaply.
    """
    start = start or datetime.now(timezone.utc)
    result: Dict[str, PropagatedObject] = {}
    for record in records:
        try:
            result[record.norad_id] = propagate_object(
                record, start, window_hours, step_seconds
            )
        except Exception as e:
            # A single malformed TLE shouldn't take down the whole run.
            continue
    return result
