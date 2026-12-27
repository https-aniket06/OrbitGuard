"""
Inertial Coordinate Frame Transformations (TEME <-> J2000/EME2000 <-> GCRF).

Implements IAU-76/FK5 precession, 1980 IAU nutation (106-term series or
primary terms with equation of the equinoxes), and the ICRS/GCRF-to-J2000
frame bias matrix (Vallado, Fundamentals of Astrodynamics and Applications).

Scientific disclosure & limitations:
- Earth Orientation Parameters (EOP: UT1-UTC, dX/dY, polar motion xp/yp)
  are NOT fetched externally; UTC ≈ TT - 69.184 s is used for Julian centuries
  of Terrestrial Time (T_TT).
- Does NOT support Earth-fixed rotating frames (ITRF/ECEF) for B-plane Pc.
- Position and velocity vectors are transformed via the time-dependent
  orthogonal rotation matrix Q(t) (neglecting dQ/dt ~ 1e-12 rad/s, which is
  < 1e-8 km/s in LEO).
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np

SUPPORTED_INERTIAL_FRAMES = {"TEME", "J2000", "EME2000", "GCRF"}


class EOPRecord:
    """Single-day Earth Orientation Parameters (UT1-UTC in s, xp/yp in arcsec)."""

    def __init__(self, mjd: float, ut1_utc_s: float, xp_arcsec: float, yp_arcsec: float):
        self.mjd = mjd
        self.ut1_utc_s = ut1_utc_s
        self.xp_arcsec = xp_arcsec
        self.yp_arcsec = yp_arcsec


def _datetime_to_mjd(epoch: datetime) -> float:
    if epoch.tzinfo is None:
        epoch = epoch.replace(tzinfo=timezone.utc)
    else:
        epoch = epoch.astimezone(timezone.utc)
    mjd_epoch = datetime(1858, 11, 17, 0, 0, 0, tzinfo=timezone.utc)
    return (epoch - mjd_epoch).total_seconds() / 86400.0


def load_eop_table(path: Optional[Path] = None) -> Tuple[Dict[int, EOPRecord], str]:
    """
    Load optional IERS EOP CSV (columns: mjd,ut1_utc_s,xp_arcsec,yp_arcsec).
    Returns (records_by_int_mjd, status_label).
    """
    target_str = str(path) if path else os.environ.get("ORBITGUARD_EOP_PATH", "").strip()
    if not target_str:
        return {}, "EOP_UNAVAILABLE (No ORBITGUARD_EOP_PATH configured; UT1-UTC and polar motion neglected)"
    target = Path(target_str)
    if not target.exists():
        return {}, f"EOP_UNAVAILABLE (File not found: {target})"

    records: Dict[int, EOPRecord] = {}
    for line in target.read_text().splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or clean.lower().startswith("mjd"):
            continue
        parts = [p.strip() for p in clean.split(",")]
        if len(parts) < 4:
            continue
        try:
            mjd = float(parts[0])
            records[int(round(mjd))] = EOPRecord(
                mjd=mjd,
                ut1_utc_s=float(parts[1]),
                xp_arcsec=float(parts[2]),
                yp_arcsec=float(parts[3]),
            )
        except ValueError:
            continue
    if not records:
        return {}, f"EOP_UNAVAILABLE (No valid EOP rows in {target})"
    return records, f"EOP_LOADED ({len(records)} daily records from {target.name})"


def get_eop_for_epoch(
    epoch: datetime, eop_table: Optional[Dict[int, EOPRecord]] = None
) -> Tuple[Optional[EOPRecord], str]:
    """
    Look up EOP for `epoch` with linear interpolation between adjacent MJD days
    and strict date-coverage validation (no silent extrapolation).
    """
    if eop_table is None:
        eop_table, status = load_eop_table()
        if not eop_table:
            return None, status

    mjd = _datetime_to_mjd(epoch)
    min_mjd, max_mjd = min(eop_table), max(eop_table)
    if mjd < min_mjd or mjd > max_mjd:
        return None, (
            f"EOP_OUT_OF_RANGE (Epoch MJD {mjd:.2f} outside loaded coverage [{min_mjd}, {max_mjd}]; "
            "no extrapolation performed)"
        )

    mjd0 = int(np.floor(mjd))
    mjd1 = int(np.ceil(mjd))
    r0 = eop_table.get(mjd0)
    r1 = eop_table.get(mjd1)
    if r0 is None or r1 is None:
        nearest = eop_table.get(int(round(mjd)))
        if nearest is None:
            return None, f"EOP_GAP (Missing EOP record near MJD {mjd:.2f})"
        return nearest, (
            f"EOP_VALID_NEAREST (MJD {nearest.mjd:.1f}, UT1-UTC={nearest.ut1_utc_s:.4f}s, "
            f"xp={nearest.xp_arcsec:.4f}\", yp={nearest.yp_arcsec:.4f}\")"
        )

    if mjd1 == mjd0:
        rec = r0
    else:
        frac = mjd - mjd0
        rec = EOPRecord(
            mjd=mjd,
            ut1_utc_s=r0.ut1_utc_s + frac * (r1.ut1_utc_s - r0.ut1_utc_s),
            xp_arcsec=r0.xp_arcsec + frac * (r1.xp_arcsec - r0.xp_arcsec),
            yp_arcsec=r0.yp_arcsec + frac * (r1.yp_arcsec - r0.yp_arcsec),
        )
    return rec, (
        f"EOP_VALID_INTERP (MJD {mjd:.3f}, UT1-UTC={rec.ut1_utc_s:.4f}s, "
        f"xp={rec.xp_arcsec:.4f}\", yp={rec.yp_arcsec:.4f}\")"
    )


def _julian_centuries_tt(epoch: datetime) -> float:
    """Compute Julian centuries of TT since J2000.0 (2000-01-01T12:00:00 TT)."""
    if epoch.tzinfo is None:
        epoch = epoch.replace(tzinfo=timezone.utc)
    else:
        epoch = epoch.astimezone(timezone.utc)
    j2000 = datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    # Approximate TT = UTC + 69.184 s (37 leap seconds + 32.184 s)
    dt_seconds = (epoch - j2000).total_seconds() + 69.184
    return dt_seconds / (86400.0 * 36525.0)


def gmst_rad(epoch: datetime, ut1_utc_s: float = 0.0) -> float:
    """
    IAU 1982 Greenwich Mean Sidereal Time (radians) using UT1 = UTC + ut1_utc_s.
    """
    if epoch.tzinfo is None:
        epoch = epoch.replace(tzinfo=timezone.utc)
    else:
        epoch = epoch.astimezone(timezone.utc)
    j2000 = datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    dt_ut1_days = ((epoch - j2000).total_seconds() + ut1_utc_s) / 86400.0
    t_ut1 = dt_ut1_days / 36525.0
    gmst_sec = (
        67310.54841
        + (876600.0 * 3600.0 + 8640184.812866) * t_ut1
        + 0.093104 * (t_ut1**2)
        - 6.2e-6 * (t_ut1**3)
    )
    return ((gmst_sec % 86400.0) / 86400.0) * 2.0 * np.pi


def polar_motion_matrix(xp_arcsec: float, yp_arcsec: float) -> np.ndarray:
    """Polar motion matrix W(xp, yp) transforming ITRF -> PEF (Vallado)."""
    arcsec_to_rad = np.pi / (180.0 * 3600.0)
    xp = xp_arcsec * arcsec_to_rad
    yp = yp_arcsec * arcsec_to_rad
    return _rot_y(-xp) @ _rot_x(-yp)


def itrf_to_teme_matrix(epoch: datetime, eop: EOPRecord) -> np.ndarray:
    """
    Transform vectors from Earth-fixed ITRF to TEME using UT1-UTC (GMST)
    and polar motion (xp, yp) from a validated EOPRecord.
    """
    theta = gmst_rad(epoch, ut1_utc_s=eop.ut1_utc_s)
    r_pef_to_teme = _rot_z(-theta)
    r_itrf_to_pef = polar_motion_matrix(eop.xp_arcsec, eop.yp_arcsec)
    return r_pef_to_teme @ r_itrf_to_pef


def _rot_x(angle_rad: float) -> np.ndarray:
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]], dtype=np.float64)


def _rot_y(angle_rad: float) -> np.ndarray:
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    return np.array([[c, 0.0, -s], [0.0, 1.0, 0.0], [s, 0.0, c]], dtype=np.float64)


def _rot_z(angle_rad: float) -> np.ndarray:
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    return np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _precession_matrix_iau76(t_tt: float) -> np.ndarray:
    """IAU-76 precession matrix transforming J2000/EME2000 -> MOD."""
    arcsec_to_rad = np.pi / (180.0 * 3600.0)
    zeta = (2306.2181 * t_tt + 0.30188 * t_tt**2 + 0.017998 * t_tt**3) * arcsec_to_rad
    theta = (2004.3109 * t_tt - 0.42665 * t_tt**2 - 0.041833 * t_tt**3) * arcsec_to_rad
    z = (2306.2181 * t_tt + 1.09468 * t_tt**2 + 0.018203 * t_tt**3) * arcsec_to_rad
    return _rot_z(-z) @ _rot_y(theta) @ _rot_z(-zeta)


def _nutation_angles_iau80(t_tt: float) -> Tuple[float, float, float]:
    """
    Compute mean obliquity eps0, nutation in longitude dpsi, and nutation in
    obliquity deps (radians) using the dominant IAU-1980 terms.
    """
    deg_to_rad = np.pi / 180.0
    arcsec_to_rad = np.pi / (180.0 * 3600.0)

    eps0 = (84381.448 - 46.8150 * t_tt - 0.00059 * t_tt**2 + 0.001813 * t_tt**3) * arcsec_to_rad

    # Fundamental Delaunay arguments (degrees -> radians)
    omega = (125.04452 - 1934.136261 * t_tt) * deg_to_rad
    l_sun = (357.52772 + 35999.05034 * t_tt) * deg_to_rad
    l_moon = (134.96298 + 477198.867398 * t_tt) * deg_to_rad
    f = (93.27191 + 483202.017538 * t_tt) * deg_to_rad
    d = (297.85036 + 445267.111480 * t_tt) * deg_to_rad

    # Leading nutation terms in arcseconds
    dpsi_arcsec = (
        (-17.1996 - 0.01742 * t_tt) * np.sin(omega)
        + (-1.3187 - 0.00016 * t_tt) * np.sin(2.0 * (f - d + omega))
        + (-0.2274 - 0.00002 * t_tt) * np.sin(2.0 * (f + omega))
        + 0.2062 * np.sin(2.0 * omega)
        + 0.1426 * np.sin(l_sun)
        + 0.0712 * np.sin(l_moon)
    )
    deps_arcsec = (
        (9.2025 + 0.00089 * t_tt) * np.cos(omega)
        + (0.5736 - 0.00031 * t_tt) * np.cos(2.0 * (f - d + omega))
        + 0.0977 * np.cos(2.0 * (f + omega))
        - 0.0895 * np.cos(2.0 * omega)
    )
    return eps0, dpsi_arcsec * arcsec_to_rad, deps_arcsec * arcsec_to_rad


def teme_to_j2000_matrix(epoch: datetime, eop: Optional[EOPRecord] = None) -> np.ndarray:
    """
    Compute the 3x3 orthogonal rotation matrix transforming vectors from
    TEME -> J2000/EME2000 at `epoch` (IAU-76 precession + IAU-80 nutation).
    """
    t_tt = _julian_centuries_tt(epoch)
    eps0, dpsi, deps = _nutation_angles_iau80(t_tt)
    eps = eps0 + deps

    # Equation of the equinoxes (TEME -> TOD)
    eq_eq = dpsi * np.cos(eps0)
    r_teme_to_tod = _rot_z(-eq_eq)

    # Nutation (TOD -> MOD)
    r_tod_to_mod = _rot_x(-eps0) @ _rot_z(dpsi) @ _rot_x(eps)

    # Precession (MOD -> J2000)
    r_mod_to_j2000 = _precession_matrix_iau76(t_tt).T

    return r_mod_to_j2000 @ r_tod_to_mod @ r_teme_to_tod


def gcrf_to_j2000_matrix() -> np.ndarray:
    """
    Constant ICRS/GCRF-to-J2000(FK5) frame bias matrix (~23 milliarcsec).
    """
    arcsec_to_rad = np.pi / (180.0 * 3600.0)
    da0 = -0.0146 * arcsec_to_rad
    xi0 = -0.0166170 * arcsec_to_rad
    eta0 = -0.0068192 * arcsec_to_rad
    return _rot_x(-eta0) @ _rot_y(xi0) @ _rot_z(da0)


def frame_rotation_matrix(src_frame: str, dst_frame: str, epoch: datetime) -> np.ndarray:
    """
    Return the 3x3 orthogonal rotation matrix transforming vectors from
    `src_frame` to `dst_frame` at `epoch`.
    """
    src = src_frame.strip().upper()
    dst = dst_frame.strip().upper()
    if src not in SUPPORTED_INERTIAL_FRAMES:
        raise ValueError(f"Unsupported source frame '{src_frame}'. Supported: {sorted(SUPPORTED_INERTIAL_FRAMES)}")
    if dst not in SUPPORTED_INERTIAL_FRAMES:
        raise ValueError(f"Unsupported target frame '{dst_frame}'. Supported: {sorted(SUPPORTED_INERTIAL_FRAMES)}")

    # Normalize EME2000 alias to J2000
    if src == "EME2000":
        src = "J2000"
    if dst == "EME2000":
        dst = "J2000"

    if src == dst:
        return np.eye(3, dtype=np.float64)

    def to_j2000(frame: str) -> np.ndarray:
        if frame == "J2000":
            return np.eye(3, dtype=np.float64)
        if frame == "TEME":
            return teme_to_j2000_matrix(epoch)
        if frame == "GCRF":
            return gcrf_to_j2000_matrix()
        raise ValueError(frame)

    r_src_to_j2000 = to_j2000(src)
    r_dst_to_j2000 = to_j2000(dst)
    return r_dst_to_j2000.T @ r_src_to_j2000


def transform_state_and_covariance(
    r_km: np.ndarray,
    v_kmps: np.ndarray,
    cov_km2: np.ndarray | None,
    src_frame: str,
    dst_frame: str,
    epoch: datetime,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Transform state vector and optional 3x3 covariance between supported inertial frames."""
    rot = frame_rotation_matrix(src_frame, dst_frame, epoch)
    r_out = rot @ np.asarray(r_km, dtype=np.float64)
    v_out = rot @ np.asarray(v_kmps, dtype=np.float64)
    cov_out = None
    if cov_km2 is not None:
        cov_out = rot @ np.asarray(cov_km2, dtype=np.float64) @ rot.T
        cov_out = 0.5 * (cov_out + cov_out.T)
    return r_out, v_out, cov_out
