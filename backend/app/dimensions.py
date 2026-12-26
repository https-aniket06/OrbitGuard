"""
Modular Spacecraft Dimension Provider for Combined Hard-Body Radius (HBR).

Supports:
1. Operator-supplied / verified dimensions persisted in SQLite (`spacecraft_dimensions`).
2. Optional ESA DISCOSweb API lookup when `ORBITGUARD_DISCOS_TOKEN` is configured.
3. Explicit UNAVAILABLE when dimensions cannot be established.

Strict policy:
- Never invents spacecraft dimensions from satellite names or orbital parameters.
- Distinguishes verified/operator-supplied dimensions from assumptions.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import requests
from pydantic import BaseModel, Field

from . import config


class SpacecraftDimension(BaseModel):
    norad_id: str
    radius_m: float = Field(..., gt=0)
    source: str
    retrieved_at_iso: str
    is_verified: bool = True
    notes: Optional[str] = None


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or config.HISTORY_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    return conn


def init_dimensions_table(db_path: Optional[Path] = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS spacecraft_dimensions (
                norad_id TEXT PRIMARY KEY,
                radius_m REAL NOT NULL,
                source TEXT NOT NULL,
                retrieved_at_iso TEXT NOT NULL,
                is_verified INTEGER NOT NULL DEFAULT 1,
                notes TEXT
            )
            """
        )


def save_operator_dimension(
    norad_id: str,
    radius_m: float,
    source: str = "OPERATOR_SUPPLIED",
    is_verified: bool = True,
    notes: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> SpacecraftDimension:
    init_dimensions_table(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO spacecraft_dimensions
                (norad_id, radius_m, source, retrieved_at_iso, is_verified, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (norad_id.strip(), float(radius_m), source, now_iso, 1 if is_verified else 0, notes),
        )
    return SpacecraftDimension(
        norad_id=norad_id.strip(),
        radius_m=float(radius_m),
        source=source,
        retrieved_at_iso=now_iso,
        is_verified=is_verified,
        notes=notes,
    )


def list_dimensions(db_path: Optional[Path] = None) -> List[SpacecraftDimension]:
    init_dimensions_table(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT norad_id, radius_m, source, retrieved_at_iso, is_verified, notes FROM spacecraft_dimensions ORDER BY norad_id"
        ).fetchall()
    return [
        SpacecraftDimension(
            norad_id=r["norad_id"],
            radius_m=r["radius_m"],
            source=r["source"],
            retrieved_at_iso=r["retrieved_at_iso"],
            is_verified=bool(r["is_verified"]),
            notes=r["notes"],
        )
        for r in rows
    ]


def lookup_discos(norad_id: str) -> Optional[SpacecraftDimension]:
    """
    Optional ESA DISCOSweb lookup when ORBITGUARD_DISCOS_TOKEN is configured.
    Returns None if token is absent, request fails, or span/radius is missing.
    """
    token = os.environ.get("ORBITGUARD_DISCOS_TOKEN", "").strip()
    if not token:
        return None
    try:
        resp = requests.get(
            f"https://discosweb.esoc.esa.int/api/objects?filter=eq(satno,{int(norad_id)})",
            headers={
                "Authorization": f"Bearer {token}",
                "DiscosWeb-Api-Version": "2",
            },
            timeout=8,
        )
        if not resp.ok:
            return None
        items = resp.json().get("data") or []
        if not items:
            return None
        attrs = items[0].get("attributes") or {}
        # Use maxSpan / 2 or xSectMax-derived radius only if explicitly present
        span = attrs.get("maxSpan") or attrs.get("width") or attrs.get("depth")
        if span is None or float(span) <= 0:
            return None
        radius_m = round(float(span) / 2.0, 3)
        return SpacecraftDimension(
            norad_id=str(norad_id),
            radius_m=radius_m,
            source="ESA_DISCOSWEB_API",
            retrieved_at_iso=datetime.now(timezone.utc).isoformat(),
            is_verified=True,
            notes=f"Derived from DISCOS maxSpan/dimension ({span} m).",
        )
    except Exception:
        return None


def lookup_object_radius(
    norad_id: str,
    overrides: Optional[Dict[str, float]] = None,
    db_path: Optional[Path] = None,
) -> Optional[SpacecraftDimension]:
    """
    Resolve a spacecraft's radius (m) from:
      1. Explicit request-level `overrides`
      2. Persistent SQLite `spacecraft_dimensions`
      3. Optional ESA DISCOSweb API (if token configured)
    Returns None if unavailable.
    """
    nid = str(norad_id).strip()
    if overrides and nid in overrides and overrides[nid] > 0:
        return SpacecraftDimension(
            norad_id=nid,
            radius_m=float(overrides[nid]),
            source="REQUEST_OPERATOR_SUPPLIED",
            retrieved_at_iso=datetime.now(timezone.utc).isoformat(),
            is_verified=True,
        )

    init_dimensions_table(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT norad_id, radius_m, source, retrieved_at_iso, is_verified, notes FROM spacecraft_dimensions WHERE norad_id = ?",
            (nid,),
        ).fetchone()
    if row is not None:
        return SpacecraftDimension(
            norad_id=row["norad_id"],
            radius_m=row["radius_m"],
            source=row["source"],
            retrieved_at_iso=row["retrieved_at_iso"],
            is_verified=bool(row["is_verified"]),
            notes=row["notes"],
        )

    return lookup_discos(nid)
