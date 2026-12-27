"""
CCSDS Conjunction Data Message (CDM) Parser & Probability Adapter.

Supports KVN (Key-Value Notation) and XML CDM subsets for:
- Object identifiers & names (OBJECT1 / OBJECT2)
- Encounter epoch (TCA)
- State vectors (X, Y, Z, X_DOT, Y_DOT, Z_DOT) and REF_FRAME validation
- RTN 3x3 position covariance (CR_R, CT_R, CT_T, CN_R, CN_T, CN_N)
- Optional hard-body radius / area-based radius if provided

Strict validation policy:
- Rejects malformed XML/KVN, mismatched object reference frames, or
  unsupported units with explicit error messages.
- Never silently converts incompatible coordinate frames.
- Never fabricates covariance when absent; returns UNAVAILABLE Pc.
- Not a full CCSDS 508.0-B-1 schema validator (subset parser for state +
  RTN position covariance + HBR).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np

from .frames import SUPPORTED_INERTIAL_FRAMES, get_eop_for_epoch, transform_state_and_covariance
from .maneuver import _rk4_step, rtn_to_teme_matrix
from .models import CovarianceInput, ProbabilityAssessment
from .probability import assess_conjunction_probability, validate_covariance_matrix

_SUPPORTED_INERTIAL_FRAMES = SUPPORTED_INERTIAL_FRAMES
_SUPPORTED_COV_FRAMES = {"RTN"} | _SUPPORTED_INERTIAL_FRAMES


class CDMParseError(ValueError):
    """Raised when a CDM cannot be parsed or fails frame/unit validation."""


def _strip_unit(raw_val: str) -> Tuple[float, Optional[str]]:
    parts = raw_val.strip().split()
    if not parts:
        raise CDMParseError("Empty numeric value in CDM.")
    try:
        val = float(parts[0])
    except ValueError as exc:
        raise CDMParseError(f"Expected numeric value, got '{raw_val}'.") from exc
    unit = parts[1].strip("[]") if len(parts) > 1 else None
    return val, unit


def _cov_to_km2(val: float, unit: Optional[str]) -> float:
    if unit is None or unit.lower() in ("m**2", "m^2", "m2"):
        return val * 1e-6
    if unit.lower() in ("km**2", "km^2", "km2"):
        return val
    raise CDMParseError(f"Unsupported covariance unit '{unit}'. Expected m**2 or km**2.")


def _pos_to_km(val: float, unit: Optional[str]) -> float:
    if unit is None or unit.lower() == "km":
        return val
    if unit.lower() == "m":
        return val * 1e-3
    raise CDMParseError(f"Unsupported position unit '{unit}'. Expected km or m.")


def _vel_to_kmps(val: float, unit: Optional[str]) -> float:
    if unit is None or unit.lower() in ("km/s", "km/s**1"):
        return val
    if unit.lower() == "m/s":
        return val * 1e-3
    raise CDMParseError(f"Unsupported velocity unit '{unit}'. Expected km/s or m/s.")


def _parse_kvn(text: str) -> Dict[str, object]:
    """Parse KVN CDM into header + object1 + object2 dicts."""
    header: Dict[str, str] = {}
    objects: List[Dict[str, Tuple[str, Optional[str]]]] = []
    current: Optional[Dict[str, Tuple[str, Optional[str]]]] = None

    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("COMMENT"):
            continue
        if "=" not in clean:
            continue
        key, raw_val = [p.strip() for p in clean.split("=", 1)]
        key_u = key.upper()

        if key_u == "OBJECT":
            current = {"OBJECT": (raw_val, None)}
            objects.append(current)
            continue

        m = re.match(r"^([^\[\s]+)(?:\s+\[([^\]]+)\])?$", raw_val)
        val_str = m.group(1) if m else raw_val
        unit_str = m.group(2) if m else None

        if current is not None:
            current[key_u] = (val_str, unit_str)
        else:
            header[key_u] = val_str

    if len(objects) < 2:
        raise CDMParseError("CDM must contain both OBJECT1 and OBJECT2 segments.")

    return {"header": header, "obj1": objects[0], "obj2": objects[1], "format": "KVN"}


def _parse_xml(text: str) -> Dict[str, object]:
    """Parse XML CDM into header + object1 + object2 dicts."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CDMParseError(f"Malformed CDM XML: {exc}") from exc

    def local_tag(el: ET.Element) -> str:
        return el.tag.split("}", 1)[-1].upper()

    header: Dict[str, str] = {}
    for el in root.iter():
        tag = local_tag(el)
        if tag in ("TCA", "MISS_DISTANCE", "RELATIVE_SPEED") and el.text:
            header[tag] = el.text.strip()

    segments = [el for el in root.iter() if local_tag(el) == "SEGMENT"]
    if len(segments) < 2:
        raise CDMParseError("CDM XML must contain at least two <segment> blocks (OBJECT1 & OBJECT2).")

    def extract_seg(seg: ET.Element) -> Dict[str, Tuple[str, Optional[str]]]:
        data: Dict[str, Tuple[str, Optional[str]]] = {}
        for el in seg.iter():
            if el.text and el.text.strip() and len(list(el)) == 0:
                tag = local_tag(el)
                data[tag] = (el.text.strip(), el.attrib.get("units"))
        return data

    return {
        "header": header,
        "obj1": extract_seg(segments[0]),
        "obj2": extract_seg(segments[1]),
        "format": "XML",
    }


def _extract_state_and_cov(
    seg: Dict[str, Tuple[str, Optional[str]]], label: str
) -> Tuple[str, str, str, np.ndarray, np.ndarray, Optional[np.ndarray], Optional[str]]:
    designator = seg.get("OBJECT_DESIGNATOR", ("UNKNOWN", None))[0]
    name = seg.get("OBJECT_NAME", (designator, None))[0]
    ref_frame = seg.get("REF_FRAME", ("", None))[0].upper()

    if ref_frame == "ITRF":
        raise CDMParseError(
            f"{label} REF_FRAME 'ITRF' is an Earth-fixed rotating frame and is not supported for inertial B-plane evaluation. Supported inertial frames: {sorted(_SUPPORTED_INERTIAL_FRAMES)}."
        )
    if not ref_frame or ref_frame not in _SUPPORTED_INERTIAL_FRAMES:
        raise CDMParseError(
            f"{label} REF_FRAME '{ref_frame or 'MISSING'}' is unsupported. Supported inertial frames: {sorted(_SUPPORTED_INERTIAL_FRAMES)}."
        )

    required_state = ("X", "Y", "Z", "X_DOT", "Y_DOT", "Z_DOT")
    if not all(k in seg for k in required_state):
        raise CDMParseError(f"{label} is missing required state vector fields {required_state}.")

    r = np.array(
        [
            _pos_to_km(float(seg["X"][0]), seg["X"][1]),
            _pos_to_km(float(seg["Y"][0]), seg["Y"][1]),
            _pos_to_km(float(seg["Z"][0]), seg["Z"][1]),
        ],
        dtype=np.float64,
    )
    v = np.array(
        [
            _vel_to_kmps(float(seg["X_DOT"][0]), seg["X_DOT"][1]),
            _vel_to_kmps(float(seg["Y_DOT"][0]), seg["Y_DOT"][1]),
            _vel_to_kmps(float(seg["Z_DOT"][0]), seg["Z_DOT"][1]),
        ],
        dtype=np.float64,
    )

    rtn_keys = ("CR_R", "CT_R", "CT_T", "CN_R", "CN_T", "CN_N")
    xyz_keys = ("CX_X", "CY_X", "CY_Y", "CZ_X", "CZ_Y", "CZ_Z")
    has_rtn = all(k in seg for k in rtn_keys)
    has_xyz = all(k in seg for k in xyz_keys)

    if not has_rtn and not has_xyz:
        return designator, name, ref_frame, r, v, None, None

    cov_frame = seg.get("COV_REF_FRAME", seg.get("COVARIANCE_REF_FRAME", ("", None)))[0].upper()
    if not cov_frame:
        raise CDMParseError(
            f"{label} is missing COV_REF_FRAME metadata for covariance matrix. Supported covariance frames: RTN (for CR_R..CN_N) or {sorted(_SUPPORTED_INERTIAL_FRAMES)} (for CX_X..CZ_Z)."
        )
    if cov_frame == "ITRF":
        raise CDMParseError(
            f"{label} COV_REF_FRAME 'ITRF' is an Earth-fixed rotating frame and is not supported. Supported: RTN or {sorted(_SUPPORTED_INERTIAL_FRAMES)}."
        )
    if cov_frame not in _SUPPORTED_COV_FRAMES:
        raise CDMParseError(
            f"{label} unsupported COV_REF_FRAME '{cov_frame}'. Supported covariance frames: {sorted(_SUPPORTED_COV_FRAMES)}."
        )

    if cov_frame == "RTN":
        if not has_rtn:
            raise CDMParseError(
                f"{label} declares COV_REF_FRAME=RTN but is missing RTN covariance keys {rtn_keys}."
            )
        c_rr = _cov_to_km2(float(seg["CR_R"][0]), seg["CR_R"][1])
        c_tr = _cov_to_km2(float(seg["CT_R"][0]), seg["CT_R"][1])
        c_tt = _cov_to_km2(float(seg["CT_T"][0]), seg["CT_T"][1])
        c_nr = _cov_to_km2(float(seg["CN_R"][0]), seg["CN_R"][1])
        c_nt = _cov_to_km2(float(seg["CN_T"][0]), seg["CN_T"][1])
        c_nn = _cov_to_km2(float(seg["CN_N"][0]), seg["CN_N"][1])
        cov_rtn = np.array(
            [[c_rr, c_tr, c_nr], [c_tr, c_tt, c_nt], [c_nr, c_nt, c_nn]],
            dtype=np.float64,
        )
        ok, _, err = validate_covariance_matrix(cov_rtn.tolist())
        if not ok:
            raise CDMParseError(f"{label} RTN covariance validation failed: {err}")
        rot = rtn_to_teme_matrix(r, v)
        cov_inertial = rot @ cov_rtn @ rot.T
        cov_inertial = 0.5 * (cov_inertial + cov_inertial.T)
        return designator, name, ref_frame, r, v, cov_inertial, "RTN"

    # Inertial covariance frame (EME2000 / GCRF / TEME / J2000)
    if cov_frame != ref_frame:
        raise CDMParseError(
            f"{label} COV_REF_FRAME '{cov_frame}' does not match state REF_FRAME '{ref_frame}'. Refusing silent frame reinterpretation."
        )
    if not has_xyz:
        raise CDMParseError(
            f"{label} declares COV_REF_FRAME={cov_frame} which requires Cartesian covariance keys {xyz_keys} (CR_R..CN_N are RTN-only)."
        )
    c_xx = _cov_to_km2(float(seg["CX_X"][0]), seg["CX_X"][1])
    c_yx = _cov_to_km2(float(seg["CY_X"][0]), seg["CY_X"][1])
    c_yy = _cov_to_km2(float(seg["CY_Y"][0]), seg["CY_Y"][1])
    c_zx = _cov_to_km2(float(seg["CZ_X"][0]), seg["CZ_X"][1])
    c_zy = _cov_to_km2(float(seg["CZ_Y"][0]), seg["CZ_Y"][1])
    c_zz = _cov_to_km2(float(seg["CZ_Z"][0]), seg["CZ_Z"][1])
    cov_xyz = np.array(
        [[c_xx, c_yx, c_zx], [c_yx, c_yy, c_zy], [c_zx, c_zy, c_zz]],
        dtype=np.float64,
    )
    ok, _, err = validate_covariance_matrix(cov_xyz.tolist())
    if not ok:
        raise CDMParseError(f"{label} {cov_frame} covariance validation failed: {err}")
    return designator, name, ref_frame, r, v, cov_xyz, cov_frame


def _parse_iso_utc(raw: str, label: str) -> datetime:
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError as exc:
        raise CDMParseError(f"Invalid ISO timestamp for {label}: '{raw}'.") from exc


def _propagate_state_j2(r_km: np.ndarray, v_kmps: np.ndarray, dt_seconds: float) -> Tuple[np.ndarray, np.ndarray]:
    """Propagate a Cartesian state vector by `dt_seconds` using two-body + J2 RK4."""
    if abs(dt_seconds) < 1e-6:
        return r_km, v_kmps
    n_steps = max(1, int(np.ceil(abs(dt_seconds) / 10.0)))
    h = dt_seconds / n_steps
    r, v = r_km.copy(), v_kmps.copy()
    for _ in range(n_steps):
        r, v = _rk4_step(r, v, h)
    return r, v


def _vel_cov_to_km2_s(val: float, unit: Optional[str]) -> float:
    """Convert position-velocity cross-covariance to km^2/s."""
    if unit is None or unit.lower() in ("m**2/s", "m^2/s", "m2/s"):
        return val * 1e-6
    if unit.lower() in ("km**2/s", "km^2/s", "km2/s"):
        return val
    raise CDMParseError(f"Unsupported position-velocity covariance unit '{unit}'. Expected m**2/s or km**2/s.")


def _vel2_cov_to_km2_s2(val: float, unit: Optional[str]) -> float:
    """Convert velocity-velocity covariance to km^2/s^2."""
    if unit is None or unit.lower() in ("m**2/s**2", "m^2/s^2", "m2/s2"):
        return val * 1e-6
    if unit.lower() in ("km**2/s**2", "km^2/s^2", "km2/s2"):
        return val
    raise CDMParseError(f"Unsupported velocity covariance unit '{unit}'. Expected m**2/s**2 or km**2/s**2.")


def _validate_6x6_covariance(cov6: np.ndarray, label: str) -> np.ndarray:
    if cov6.shape != (6, 6) or not np.all(np.isfinite(cov6)):
        raise CDMParseError(f"{label} 6x6 covariance contains non-finite values.")
    if not np.allclose(cov6, cov6.T, rtol=1e-6, atol=1e-12):
        raise CDMParseError(f"{label} 6x6 covariance is not symmetric.")
    cov6 = 0.5 * (cov6 + cov6.T)
    eigvals = np.linalg.eigvalsh(cov6)
    if np.any(eigvals <= 0.0):
        raise CDMParseError(f"{label} 6x6 covariance is not positive-definite (min eigenvalue {eigvals.min():.3e}).")
    return cov6


def _compute_j2_stm(r_km: np.ndarray, v_kmps: np.ndarray, dt_seconds: float) -> np.ndarray:
    """
    Compute the 6x6 State Transition Matrix Phi(t0 + dt, t0) via central finite
    differences of the two-body + J2 RK4 propagator.
    """
    eps_r = 1e-4  # km
    eps_v = 1e-7  # km/s
    x0 = np.concatenate([r_km, v_kmps])
    phi = np.zeros((6, 6), dtype=np.float64)
    for j in range(6):
        dx = np.zeros(6, dtype=np.float64)
        dx[j] = eps_r if j < 3 else eps_v
        xp = x0 + dx
        xm = x0 - dx
        rp, vp = _propagate_state_j2(xp[:3], xp[3:], dt_seconds)
        rm, vm = _propagate_state_j2(xm[:3], xm[3:], dt_seconds)
        fp = np.concatenate([rp, vp])
        fm = np.concatenate([rm, vm])
        phi[:, j] = (fp - fm) / (2.0 * dx[j])
    return phi


def _extract_6x6_cov_if_present(
    seg: Dict[str, Tuple[str, Optional[str]]],
    cov_frame: str,
    r: np.ndarray,
    v: np.ndarray,
    label: str,
) -> Optional[np.ndarray]:
    """
    Extract a 6x6 state covariance matrix in the segment's inertial frame if all
    21 lower-triangular CCSDS terms are present; otherwise return None.
    """
    if cov_frame == "RTN":
        keys_pv = ("CRDOT_R", "CRDOT_T", "CRDOT_N", "CTDOT_R", "CTDOT_T", "CTDOT_N", "CNDOT_R", "CNDOT_T", "CNDOT_N")
        keys_vv = ("CRDOT_RDOT", "CTDOT_RDOT", "CTDOT_TDOT", "CNDOT_RDOT", "CNDOT_TDOT", "CNDOT_NDOT")
        if not (all(k in seg for k in keys_pv) and all(k in seg for k in keys_vv)):
            return None
        c3 = np.array([
            [_cov_to_km2(float(seg["CR_R"][0]), seg["CR_R"][1]), _cov_to_km2(float(seg["CT_R"][0]), seg["CT_R"][1]), _cov_to_km2(float(seg["CN_R"][0]), seg["CN_R"][1])],
            [_cov_to_km2(float(seg["CT_R"][0]), seg["CT_R"][1]), _cov_to_km2(float(seg["CT_T"][0]), seg["CT_T"][1]), _cov_to_km2(float(seg["CN_T"][0]), seg["CN_T"][1])],
            [_cov_to_km2(float(seg["CN_R"][0]), seg["CN_R"][1]), _cov_to_km2(float(seg["CN_T"][0]), seg["CN_T"][1]), _cov_to_km2(float(seg["CN_N"][0]), seg["CN_N"][1])],
        ], dtype=np.float64)
        pv = np.array([
            [_vel_cov_to_km2_s(float(seg["CRDOT_R"][0]), seg["CRDOT_R"][1]), _vel_cov_to_km2_s(float(seg["CRDOT_T"][0]), seg["CRDOT_T"][1]), _vel_cov_to_km2_s(float(seg["CRDOT_N"][0]), seg["CRDOT_N"][1])],
            [_vel_cov_to_km2_s(float(seg["CTDOT_R"][0]), seg["CTDOT_R"][1]), _vel_cov_to_km2_s(float(seg["CTDOT_T"][0]), seg["CTDOT_T"][1]), _vel_cov_to_km2_s(float(seg["CTDOT_N"][0]), seg["CTDOT_N"][1])],
            [_vel_cov_to_km2_s(float(seg["CNDOT_R"][0]), seg["CNDOT_R"][1]), _vel_cov_to_km2_s(float(seg["CNDOT_T"][0]), seg["CNDOT_T"][1]), _vel_cov_to_km2_s(float(seg["CNDOT_N"][0]), seg["CNDOT_N"][1])],
        ], dtype=np.float64)
        vv = np.array([
            [_vel2_cov_to_km2_s2(float(seg["CRDOT_RDOT"][0]), seg["CRDOT_RDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CTDOT_RDOT"][0]), seg["CTDOT_RDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CNDOT_RDOT"][0]), seg["CNDOT_RDOT"][1])],
            [_vel2_cov_to_km2_s2(float(seg["CTDOT_RDOT"][0]), seg["CTDOT_RDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CTDOT_TDOT"][0]), seg["CTDOT_TDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CNDOT_TDOT"][0]), seg["CNDOT_TDOT"][1])],
            [_vel2_cov_to_km2_s2(float(seg["CNDOT_RDOT"][0]), seg["CNDOT_RDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CNDOT_TDOT"][0]), seg["CNDOT_TDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CNDOT_NDOT"][0]), seg["CNDOT_NDOT"][1])],
        ], dtype=np.float64)
        cov6_rtn = np.block([[c3, pv.T], [pv, vv]])
        _validate_6x6_covariance(cov6_rtn, label)
        rot = rtn_to_teme_matrix(r, v)
        q6 = np.block([[rot, np.zeros((3, 3))], [np.zeros((3, 3)), rot]])
        cov6_in = q6 @ cov6_rtn @ q6.T
        return 0.5 * (cov6_in + cov6_in.T)

    # Cartesian inertial 6x6
    keys_pv = ("CXDOT_X", "CXDOT_Y", "CXDOT_Z", "CYDOT_X", "CYDOT_Y", "CYDOT_Z", "CZDOT_X", "CZDOT_Y", "CZDOT_Z")
    keys_vv = ("CXDOT_XDOT", "CYDOT_XDOT", "CYDOT_YDOT", "CZDOT_XDOT", "CZDOT_YDOT", "CZDOT_ZDOT")
    if not (all(k in seg for k in keys_pv) and all(k in seg for k in keys_vv)):
        return None
    c3 = np.array([
        [_cov_to_km2(float(seg["CX_X"][0]), seg["CX_X"][1]), _cov_to_km2(float(seg["CY_X"][0]), seg["CY_X"][1]), _cov_to_km2(float(seg["CZ_X"][0]), seg["CZ_X"][1])],
        [_cov_to_km2(float(seg["CY_X"][0]), seg["CY_X"][1]), _cov_to_km2(float(seg["CY_Y"][0]), seg["CY_Y"][1]), _cov_to_km2(float(seg["CZ_Y"][0]), seg["CZ_Y"][1])],
        [_cov_to_km2(float(seg["CZ_X"][0]), seg["CZ_X"][1]), _cov_to_km2(float(seg["CZ_Y"][0]), seg["CZ_Y"][1]), _cov_to_km2(float(seg["CZ_Z"][0]), seg["CZ_Z"][1])],
    ], dtype=np.float64)
    pv = np.array([
        [_vel_cov_to_km2_s(float(seg["CXDOT_X"][0]), seg["CXDOT_X"][1]), _vel_cov_to_km2_s(float(seg["CXDOT_Y"][0]), seg["CXDOT_Y"][1]), _vel_cov_to_km2_s(float(seg["CXDOT_Z"][0]), seg["CXDOT_Z"][1])],
        [_vel_cov_to_km2_s(float(seg["CYDOT_X"][0]), seg["CYDOT_X"][1]), _vel_cov_to_km2_s(float(seg["CYDOT_Y"][0]), seg["CYDOT_Y"][1]), _vel_cov_to_km2_s(float(seg["CYDOT_Z"][0]), seg["CYDOT_Z"][1])],
        [_vel_cov_to_km2_s(float(seg["CZDOT_X"][0]), seg["CZDOT_X"][1]), _vel_cov_to_km2_s(float(seg["CZDOT_Y"][0]), seg["CZDOT_Y"][1]), _vel_cov_to_km2_s(float(seg["CZDOT_Z"][0]), seg["CZDOT_Z"][1])],
    ], dtype=np.float64)
    vv = np.array([
        [_vel2_cov_to_km2_s2(float(seg["CXDOT_XDOT"][0]), seg["CXDOT_XDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CYDOT_XDOT"][0]), seg["CYDOT_XDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CZDOT_XDOT"][0]), seg["CZDOT_XDOT"][1])],
        [_vel2_cov_to_km2_s2(float(seg["CYDOT_XDOT"][0]), seg["CYDOT_XDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CYDOT_YDOT"][0]), seg["CYDOT_YDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CZDOT_YDOT"][0]), seg["CZDOT_YDOT"][1])],
        [_vel2_cov_to_km2_s2(float(seg["CZDOT_XDOT"][0]), seg["CZDOT_XDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CZDOT_YDOT"][0]), seg["CZDOT_YDOT"][1]), _vel2_cov_to_km2_s2(float(seg["CZDOT_ZDOT"][0]), seg["CZDOT_ZDOT"][1])],
    ], dtype=np.float64)
    cov6 = np.block([[c3, pv.T], [pv, vv]])
    return _validate_6x6_covariance(cov6, label)


def parse_and_evaluate_cdm(
    content: str,
    hard_body_radius_m: Optional[float] = None,
    allow_assumed_hbr: bool = False,
) -> Dict[str, object]:
    """
    Parse a KVN or XML CCSDS CDM, validate frames and epochs, convert supported
    inertial frames to a common evaluation frame at TCA, and evaluate 2D B-plane Pc.
    """
    stripped = content.strip()
    if not stripped:
        raise CDMParseError("CDM content is empty.")

    parsed = _parse_xml(stripped) if stripped.startswith("<") else _parse_kvn(stripped)
    header: Dict[str, str] = parsed["header"]  # type: ignore[assignment]
    obj1_seg: Dict[str, Tuple[str, Optional[str]]] = parsed["obj1"]  # type: ignore[assignment]
    obj2_seg: Dict[str, Tuple[str, Optional[str]]] = parsed["obj2"]  # type: ignore[assignment]

    tca = header.get("TCA")
    if not tca:
        raise CDMParseError("CDM is missing required encounter epoch (TCA).")
    tca_dt = _parse_iso_utc(tca, "TCA")

    id1, name1, frame1, r1, v1, cov1, cov_frame1 = _extract_state_and_cov(obj1_seg, "OBJECT1")
    id2, name2, frame2, r2, v2, cov2, cov_frame2 = _extract_state_and_cov(obj2_seg, "OBJECT2")

    # Optional epoch metadata per object
    s_epoch1_raw = (obj1_seg.get("STATE_EPOCH") or obj1_seg.get("EPOCH") or (tca, None))[0]
    s_epoch2_raw = (obj2_seg.get("STATE_EPOCH") or obj2_seg.get("EPOCH") or (tca, None))[0]
    c_epoch1_raw = (obj1_seg.get("COV_EPOCH") or obj1_seg.get("COVARIANCE_EPOCH") or (s_epoch1_raw, None))[0]
    c_epoch2_raw = (obj2_seg.get("COV_EPOCH") or obj2_seg.get("COVARIANCE_EPOCH") or (s_epoch2_raw, None))[0]

    s_dt1 = _parse_iso_utc(s_epoch1_raw, "OBJECT1 STATE_EPOCH")
    s_dt2 = _parse_iso_utc(s_epoch2_raw, "OBJECT2 STATE_EPOCH")
    c_dt1 = _parse_iso_utc(c_epoch1_raw, "OBJECT1 COV_EPOCH")
    c_dt2 = _parse_iso_utc(c_epoch2_raw, "OBJECT2 COV_EPOCH")

    # Propagate state vectors to TCA if explicitly given at a different epoch
    state_prop_notes: List[str] = []
    dt1_s = (tca_dt - s_dt1).total_seconds()
    dt2_s = (tca_dt - s_dt2).total_seconds()
    if abs(dt1_s) > 1.0:
        if abs(dt1_s) > 72.0 * 3600.0:
            raise CDMParseError(f"OBJECT1 STATE_EPOCH is {dt1_s/3600.0:.1f}h from TCA; exceeds safe 72h J2 propagation limit.")
        r1, v1 = _propagate_state_j2(r1, v1, dt1_s)
        state_prop_notes.append(f"OBJECT1 state propagated {dt1_s:.1f}s to TCA via two-body+J2 RK4.")
    if abs(dt2_s) > 1.0:
        if abs(dt2_s) > 72.0 * 3600.0:
            raise CDMParseError(f"OBJECT2 STATE_EPOCH is {dt2_s/3600.0:.1f}h from TCA; exceeds safe 72h J2 propagation limit.")
        r2, v2 = _propagate_state_j2(r2, v2, dt2_s)
        state_prop_notes.append(f"OBJECT2 state propagated {dt2_s:.1f}s to TCA via two-body+J2 RK4.")

    # Convert mixed supported inertial frames to common J2000 frame at TCA
    _, eop_status = get_eop_for_epoch(tca_dt)
    frame_converted = False
    eval_frame = frame1
    if frame1 != frame2:
        eval_frame = "J2000"
        r1, v1, cov1 = transform_state_and_covariance(r1, v1, cov1, frame1, eval_frame, tca_dt)
        r2, v2, cov2 = transform_state_and_covariance(r2, v2, cov2, frame2, eval_frame, tca_dt)
        frame_converted = True

    # Covariance epoch consistency: propagate via 6x6 J2 STM if full 6x6 covariance
    # is available; otherwise refuse to fabricate covariance growth for 3x3-only CDMs.
    dt_cov1_s = (tca_dt - c_dt1).total_seconds()
    dt_cov2_s = (tca_dt - c_dt2).total_seconds()
    cov1_needs_prop = cov1 is not None and abs(dt_cov1_s) > 1.0
    cov2_needs_prop = cov2 is not None and abs(dt_cov2_s) > 1.0
    cov_epoch_mismatch = False
    cov_prop_method = "NONE (Evaluated at source TCA epoch)"

    if cov1_needs_prop or cov2_needs_prop:
        # Check if 6x6 covariance is available at source epoch for any object needing propagation
        r1_src, v1_src = _propagate_state_j2(r1, v1, -dt1_s) if abs(dt1_s) > 1.0 else (r1, v1)
        r2_src, v2_src = _propagate_state_j2(r2, v2, -dt2_s) if abs(dt2_s) > 1.0 else (r2, v2)
        cov6_1 = _extract_6x6_cov_if_present(obj1_seg, cov_frame1 or "RTN", r1_src, v1_src, "OBJECT1") if cov1_needs_prop else None
        cov6_2 = _extract_6x6_cov_if_present(obj2_seg, cov_frame2 or "RTN", r2_src, v2_src, "OBJECT2") if cov2_needs_prop else None

        if (cov1_needs_prop and cov6_1 is None) or (cov2_needs_prop and cov6_2 is None):
            cov_epoch_mismatch = True
        else:
            if cov1_needs_prop and cov6_1 is not None:
                phi1 = _compute_j2_stm(r1_src, v1_src, dt_cov1_s)
                c6_tca1 = phi1 @ cov6_1 @ phi1.T
                cov1 = 0.5 * (c6_tca1[:3, :3] + c6_tca1[:3, :3].T)
                if frame_converted and frame1 != eval_frame:
                    _, _, cov1 = transform_state_and_covariance(r1, v1, cov1, frame1, eval_frame, tca_dt)
            if cov2_needs_prop and cov6_2 is not None:
                phi2 = _compute_j2_stm(r2_src, v2_src, dt_cov2_s)
                c6_tca2 = phi2 @ cov6_2 @ phi2.T
                cov2 = 0.5 * (c6_tca2[:3, :3] + c6_tca2[:3, :3].T)
                if frame_converted and frame2 != eval_frame:
                    _, _, cov2 = transform_state_and_covariance(r2, v2, cov2, frame2, eval_frame, tca_dt)
            cov_prop_method = "LINEARIZED_6X6_J2_STM (Phi * C_0 * Phi^T, zero process noise)"

    # Check if HBR is embedded in CDM
    cdm_hbr_m = hard_body_radius_m
    cdm_hbr_src = "USER_SUPPLIED_COMBINED_HBR" if hard_body_radius_m is not None else None
    for seg in (obj1_seg, obj2_seg):
        if cdm_hbr_m is None and "HARD_BODY_RADIUS" in seg:
            val_str, unit = seg["HARD_BODY_RADIUS"]
            cdm_hbr_m = float(val_str) * (1000.0 if unit == "km" else 1.0)
            cdm_hbr_src = "CDM_HARD_BODY_RADIUS"

    if cov_epoch_mismatch:
        cov_in_1 = None
        cov_in_2 = None
        cov_prop_method = "UNSUPPORTED (Covariance epoch != TCA; 3x3 covariance not propagated without 6x6 STM)"
    else:
        cov_in_1 = (
            CovarianceInput(
                matrix_km2=cov1.tolist(),
                source=f"CCSDS_CDM_{parsed['format']} ({cov_frame1}->{eval_frame})",
            )
            if cov1 is not None
            else None
        )
        cov_in_2 = (
            CovarianceInput(
                matrix_km2=cov2.tolist(),
                source=f"CCSDS_CDM_{parsed['format']} ({cov_frame2}->{eval_frame})",
            )
            if cov2 is not None
            else None
        )

    prob: ProbabilityAssessment = assess_conjunction_probability(
        r_a_km=r1,
        v_a_kmps=v1,
        r_b_km=r2,
        v_b_kmps=v2,
        covariance_a=cov_in_1,
        covariance_b=cov_in_2,
        hard_body_radius_m=cdm_hbr_m,
        hard_body_radius_source=cdm_hbr_src,
        allow_assumed_hbr=allow_assumed_hbr,
    )
    if cov_epoch_mismatch:
        prob.uncertainty_status = "UNSUPPORTED_COVARIANCE_EPOCH"
        prob.covariance_source = (
            f"UNPROPAGATED (COV_EPOCH1={c_dt1.isoformat()}, COV_EPOCH2={c_dt2.isoformat()}, TCA={tca_dt.isoformat()})"
        )
        prob.limitations.insert(
            0,
            "Covariance epoch differs from TCA; OrbitGuard refuses to fabricate covariance growth for 3x3-only CDMs without a 6x6 state-transition matrix.",
        )
    if frame_converted:
        prob.limitations.append(
            f"Transformed {frame1}/{frame2} to common {eval_frame} via IAU-76/FK5 without external EOP (UT1-UTC/polar motion neglected)."
        )
    if state_prop_notes:
        prob.limitations.extend(state_prop_notes)

    miss_km = round(float(np.linalg.norm(r1 - r2)), 4)
    rel_vel_kmps = round(float(np.linalg.norm(v1 - v2)), 4)

    return {
        "format": parsed["format"],
        "tca_iso": tca_dt.isoformat(),
        "reference_frame": eval_frame,
        "eop_status": eop_status,
        "frame_conversion_applied": frame_converted,
        "state_epoch_1_iso": s_dt1.isoformat(),
        "state_epoch_2_iso": s_dt2.isoformat(),
        "covariance_epoch_1_iso": c_dt1.isoformat() if cov1 is not None else None,
        "covariance_epoch_2_iso": c_dt2.isoformat() if cov2 is not None else None,
        "covariance_propagation_method": cov_prop_method,
        "object1_id": id1,
        "object1_name": name1,
        "object2_id": id2,
        "object2_name": name2,
        "miss_distance_km": miss_km,
        "relative_velocity_kmps": rel_vel_kmps,
        "covariance_parsed": cov1 is not None and cov2 is not None and not cov_epoch_mismatch,
        "probability": prob,
    }
