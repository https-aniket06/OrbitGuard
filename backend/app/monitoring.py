"""
Persistent Satellite Watchlists, Conjunction Alerts, and Notifications.

Design principles:
- Strictly scoped by `owner_scope` (X-Operator-Scope header or 'default').
- Never fabricates Pc, covariance, or collision confirmations.
- Alert deduplication groups repeated detections of the same sorted NORAD pair
  for a watchlist within 15-minute TCA buckets (updates existing active alert
  if miss distance or risk score changes meaningfully; re-alerts if a dismissed
  event recurs in a new TCA bucket).
- Email notifications are optional and disabled cleanly unless ORBITGUARD_SMTP_*
  environment variables are configured.
"""

from __future__ import annotations

import json
import os
import re
import smtplib
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import config, history, migrations
from .conjunction import find_conjunctions
from .logging_utils import get_logger
from .models import (
    ConjunctionEvent,
    ConjunctionRequest,
    ConjunctionResponse,
    MonitoringAlertRecord,
    NotificationRecord,
    ScreenedObjectPosition,
    WatchlistCreateRequest,
    WatchlistRecord,
    WatchlistScreeningResult,
    WatchlistUpdateRequest,
)
from .propagator import PropagatedObject, propagate_object
from .risk_scoring import score_all
from .tle_fetcher import TLEFetchError, get_tles_with_provenance, parse_tle_epoch, tle_age_hours

logger = get_logger("orbitguard.monitoring")

_NORAD_RE = re.compile(r"^\d{1,9}$")
_ALLOWED_CHANNELS = {"IN_APP", "EMAIL"}
_VALID_ALERT_STATES = {"NEW", "ACKNOWLEDGED", "RESOLVED", "DISMISSED"}


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or config.HISTORY_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _normalize_norad_ids(norad_ids: List[str]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for raw in norad_ids:
        nid = raw.strip()
        if not _NORAD_RE.match(nid):
            raise ValueError(f"Invalid NORAD ID '{raw}'. Expected 1-9 digits.")
        if nid in seen:
            raise ValueError(f"Duplicate NORAD ID '{nid}' in watchlist.")
        seen.add(nid)
        cleaned.append(nid)
    return cleaned


def _normalize_channels(channels: List[str]) -> List[str]:
    cleaned = []
    for ch in channels:
        cu = ch.strip().upper()
        if cu not in _ALLOWED_CHANNELS:
            raise ValueError(f"Unsupported notification channel '{ch}'. Allowed: {sorted(_ALLOWED_CHANNELS)}")
        if cu not in cleaned:
            cleaned.append(cu)
    return cleaned or ["IN_APP"]


def _row_to_watchlist(row: sqlite3.Row) -> WatchlistRecord:
    return WatchlistRecord(
        watchlist_id=row["watchlist_id"],
        owner_scope=row["owner_scope"],
        name=row["name"],
        description=row["description"],
        norad_ids=json.loads(row["norad_ids_json"]),
        enabled=bool(row["enabled"]),
        catalog_group=row["catalog_group"],
        use_sample_data=bool(row["use_sample_data"]),
        interval_minutes=float(row["interval_minutes"]),
        window_hours=float(row["window_hours"]),
        threshold_km=float(row["threshold_km"]),
        step_seconds=float(row["step_seconds"]),
        risk_alert_threshold=float(row["risk_alert_threshold"]),
        notification_channels=json.loads(row["notification_channels_json"]),
        retention_days=int(row["retention_days"]),
        timezone_display=row["timezone_display"],
        last_run_id=row["last_run_id"],
        last_screened_at_iso=row["last_screened_at_iso"],
        next_run_at_iso=row["next_run_at_iso"],
        last_status=row["last_status"],
        last_error=row["last_error"],
        created_at_iso=row["created_at_iso"],
        updated_at_iso=row["updated_at_iso"],
    )


def _ensure_migrated(db_path: Optional[Path] = None) -> None:
    if migrations.get_schema_version(db_path) < 3:
        migrations.run_migrations(db_path)


def create_watchlist(
    req: WatchlistCreateRequest,
    owner_scope: str = "default",
    now: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> WatchlistRecord:
    _ensure_migrated(db_path)
    nids = _normalize_norad_ids(req.norad_ids)
    channels = _normalize_channels(req.notification_channels)
    cur_dt = now or datetime.now(timezone.utc)
    ts = cur_dt.isoformat()
    next_run = (cur_dt + timedelta(minutes=float(req.interval_minutes))).isoformat() if req.enabled else None
    wid = str(uuid.uuid4())
    with closing(_connect(db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO watchlists (
                watchlist_id, owner_scope, name, description, norad_ids_json,
                enabled, catalog_group, use_sample_data, interval_minutes,
                window_hours, threshold_km, step_seconds, risk_alert_threshold,
                notification_channels_json, retention_days, timezone_display,
                next_run_at_iso, last_status, created_at_iso, updated_at_iso
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEVER_RUN', ?, ?)
            """,
            (
                wid,
                owner_scope,
                req.name.strip(),
                req.description.strip(),
                json.dumps(nids),
                1 if req.enabled else 0,
                req.catalog_group.strip(),
                1 if req.use_sample_data else 0,
                float(req.interval_minutes),
                float(req.window_hours),
                float(req.threshold_km),
                float(req.step_seconds),
                float(req.risk_alert_threshold),
                json.dumps(channels),
                int(req.retention_days),
                req.timezone_display.strip(),
                next_run,
                ts,
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM watchlists WHERE watchlist_id = ?", (wid,)).fetchone()
    return _row_to_watchlist(row)


def list_watchlists(owner_scope: str = "default", db_path: Optional[Path] = None) -> List[WatchlistRecord]:
    _ensure_migrated(db_path)
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM watchlists
             WHERE owner_scope = ? AND deleted_at_iso IS NULL
             ORDER BY created_at_iso DESC
            """,
            (owner_scope,),
        ).fetchall()
    return [_row_to_watchlist(r) for r in rows]


def get_watchlist(
    watchlist_id: str, owner_scope: str = "default", db_path: Optional[Path] = None
) -> Optional[WatchlistRecord]:
    _ensure_migrated(db_path)
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            """
            SELECT * FROM watchlists
             WHERE watchlist_id = ? AND owner_scope = ? AND deleted_at_iso IS NULL
            """,
            (watchlist_id, owner_scope),
        ).fetchone()
    return _row_to_watchlist(row) if row else None


def update_watchlist(
    watchlist_id: str,
    req: WatchlistUpdateRequest,
    owner_scope: str = "default",
    now: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> Optional[WatchlistRecord]:
    existing = get_watchlist(watchlist_id, owner_scope=owner_scope, db_path=db_path)
    if existing is None:
        return None
    nids = _normalize_norad_ids(req.norad_ids) if req.norad_ids is not None else existing.norad_ids
    channels = (
        _normalize_channels(req.notification_channels)
        if req.notification_channels is not None
        else existing.notification_channels
    )
    enabled = req.enabled if req.enabled is not None else existing.enabled
    cur_dt = now or datetime.now(timezone.utc)
    next_run = existing.next_run_at_iso
    if enabled and not existing.enabled:
        next_run = cur_dt.isoformat()
    elif not enabled:
        next_run = None

    with closing(_connect(db_path)) as conn, conn:
        conn.execute(
            """
            UPDATE watchlists SET
                name = ?, description = ?, norad_ids_json = ?, enabled = ?,
                catalog_group = ?, use_sample_data = ?, interval_minutes = ?,
                window_hours = ?, threshold_km = ?, step_seconds = ?,
                risk_alert_threshold = ?, notification_channels_json = ?,
                retention_days = ?, timezone_display = ?, next_run_at_iso = ?,
                updated_at_iso = ?
            WHERE watchlist_id = ? AND owner_scope = ? AND deleted_at_iso IS NULL
            """,
            (
                req.name.strip() if req.name is not None else existing.name,
                req.description.strip() if req.description is not None else existing.description,
                json.dumps(nids),
                1 if enabled else 0,
                req.catalog_group.strip() if req.catalog_group is not None else existing.catalog_group,
                1 if (req.use_sample_data if req.use_sample_data is not None else existing.use_sample_data) else 0,
                float(req.interval_minutes if req.interval_minutes is not None else existing.interval_minutes),
                float(req.window_hours if req.window_hours is not None else existing.window_hours),
                float(req.threshold_km if req.threshold_km is not None else existing.threshold_km),
                float(req.step_seconds if req.step_seconds is not None else existing.step_seconds),
                float(req.risk_alert_threshold if req.risk_alert_threshold is not None else existing.risk_alert_threshold),
                json.dumps(channels),
                int(req.retention_days if req.retention_days is not None else existing.retention_days),
                req.timezone_display.strip() if req.timezone_display is not None else existing.timezone_display,
                next_run,
                cur_dt.isoformat(),
                watchlist_id,
                owner_scope,
            ),
        )
    return get_watchlist(watchlist_id, owner_scope=owner_scope, db_path=db_path)


def delete_watchlist(
    watchlist_id: str,
    owner_scope: str = "default",
    now: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> bool:
    """Soft-delete watchlist so associated historical alerts & screening runs are preserved."""
    _ensure_migrated(db_path)
    ts = (now or datetime.now(timezone.utc)).isoformat()
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute(
            """
            UPDATE watchlists
               SET deleted_at_iso = ?, enabled = 0, next_run_at_iso = NULL, updated_at_iso = ?
             WHERE watchlist_id = ? AND owner_scope = ? AND deleted_at_iso IS NULL
            """,
            (ts, ts, watchlist_id, owner_scope),
        )
        return int(cur.rowcount or 0) > 0


def _smtp_configured() -> bool:
    return bool(
        os.environ.get("ORBITGUARD_SMTP_HOST", "").strip()
        and os.environ.get("ORBITGUARD_SMTP_FROM", "").strip()
        and os.environ.get("ORBITGUARD_ALERT_EMAIL", "").strip()
    )


def _dispatch_email_if_configured(subject: str, body: str) -> Tuple[str, Optional[str]]:
    if not _smtp_configured():
        return "DISABLED", "EMAIL NOTIFICATION DELIVERY: DISABLED — CONFIGURATION REQUIRED"
    host = os.environ["ORBITGUARD_SMTP_HOST"].strip()
    port = int(os.environ.get("ORBITGUARD_SMTP_PORT", "587"))
    username = os.environ.get("ORBITGUARD_SMTP_USERNAME", "").strip()
    password = os.environ.get("ORBITGUARD_SMTP_PASSWORD", "").strip()
    sender = os.environ["ORBITGUARD_SMTP_FROM"].strip()
    recipient = os.environ["ORBITGUARD_ALERT_EMAIL"].strip()
    use_tls = os.environ.get("ORBITGUARD_SMTP_USE_TLS", "true").strip().lower() in ("1", "true", "yes")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)

    last_err: Optional[str] = None
    for attempt in range(3):
        try:
            with smtplib.SMTP(host, port, timeout=10) as srv:
                if use_tls:
                    srv.starttls()
                if username and password:
                    srv.login(username, password)
                srv.send_message(msg)
            return "DELIVERED", None
        except Exception as exc:
            last_err = f"attempt {attempt + 1}: {type(exc).__name__}"
    return "FAILED", last_err


def _dedup_key(watchlist_id: str, norad_a: str, norad_b: str, tca_iso: str) -> str:
    pair = tuple(sorted((norad_a, norad_b)))
    dt = datetime.fromisoformat(tca_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    bucket = int(dt.timestamp() // 900)  # 15-minute TCA bucket
    return f"{watchlist_id}:{pair[0]}:{pair[1]}:{bucket}"


def run_watchlist_screening(
    watchlist: WatchlistRecord,
    *,
    job_id: Optional[str] = None,
    now: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> WatchlistScreeningResult:
    """
    Execute conjunction screening for a watchlist's protected NORAD IDs,
    persist screening run, generate deduplicated alerts, and record notifications.
    """
    _ensure_migrated(db_path)
    start = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    watched_set = set(watchlist.norad_ids)
    next_run_iso = (
        (start + timedelta(minutes=watchlist.interval_minutes)).isoformat()
        if watchlist.enabled
        else None
    )

    try:
        records, provenance = get_tles_with_provenance(
            group=watchlist.catalog_group,
            use_sample_data=watchlist.use_sample_data,
            force_refresh=False,
        )
        # Ensure watched objects are prioritized within MAX_OBJECTS_PER_RUN
        watched_recs = [r for r in records if r.norad_id in watched_set]
        other_recs = [r for r in records if r.norad_id not in watched_set]
        selected = (watched_recs + other_recs)[: config.MAX_OBJECTS_PER_RUN]

        ages = []
        stale_cnt = 0
        for rec in selected:
            age = tle_age_hours(parse_tle_epoch(rec.line1), start)
            if age is not None:
                ages.append(age)
                if age > config.STALE_TLE_THRESHOLD_HOURS:
                    stale_cnt += 1
        provenance.stale_objects_count = stale_cnt
        provenance.max_tle_age_hours = max(ages) if ages else None

        propagated: Dict[str, PropagatedObject] = {}
        for rec in selected:
            try:
                propagated[rec.norad_id] = propagate_object(
                    rec, start, watchlist.window_hours, watchlist.step_seconds
                )
            except Exception:
                continue

        raw_events = find_conjunctions(
            propagated,
            threshold_km=watchlist.threshold_km,
            propagation_start=start,
            refine_tca=True,
        )
        # Keep only events involving at least one protected watchlist object
        filtered_raw = [
            r for r in raw_events if r.norad_id_a in watched_set or r.norad_id_b in watched_set
        ]
        scored: List[ConjunctionEvent] = score_all(
            filtered_raw, threshold_km=watchlist.threshold_km, propagation_start=start
        )

        # Attach provenance & UNAVAILABLE Pc disclosure (no covariance in TLE-only runs)
        from .probability import assess_conjunction_probability
        from .models import EventProvenance

        for ev in scored:
            oa = propagated.get(ev.norad_id_a)
            ob = propagated.get(ev.norad_id_b)
            ep_a = parse_tle_epoch(oa.record.line1) if oa else None
            ep_b = parse_tle_epoch(ob.record.line1) if ob else None
            age_a = tle_age_hours(ep_a, start)
            age_b = tle_age_hours(ep_b, start)
            max_age = max([a for a in (age_a, age_b) if a is not None], default=None)
            is_stale = max_age is not None and max_age > config.STALE_TLE_THRESHOLD_HOURS
            ev.provenance = EventProvenance(
                tle_epoch_a_iso=ep_a.isoformat() if ep_a else None,
                tle_epoch_b_iso=ep_b.isoformat() if ep_b else None,
                tle_age_a_hours=age_a,
                tle_age_b_hours=age_b,
                max_tle_age_hours=max_age,
                tle_retrieved_at_iso=provenance.retrieved_at_iso,
                forecast_horizon_hours=watchlist.window_hours,
                is_stale_tle=is_stale,
                data_quality_status="STALE_TLE_DATA" if is_stale else "GOOD",
                mode=provenance.mode,
                data_source=provenance.data_source,
            )
            if oa and ob:
                idx = int(np.argmin(np.abs(oa.t_offsets - (ev.time_to_closest_approach_hours * 3600.0))))
                ev.probability = assess_conjunction_probability(
                    r_a_km=oa.positions_km[idx],
                    v_a_kmps=oa.velocities_kmps[idx],
                    r_b_km=ob.positions_km[idx],
                    v_b_kmps=ob.velocities_kmps[idx],
                )

        run_id = str(uuid.uuid4())
        resp = ConjunctionResponse(
            run_id=run_id,
            generated_at_iso=start.isoformat(),
            group=f"watchlist:{watchlist.name}",
            objects_tracked=len(propagated),
            window_hours=watchlist.window_hours,
            threshold_km=watchlist.threshold_km,
            step_seconds=watchlist.step_seconds,
            provenance=provenance,
            events=scored,
            object_positions=[
                ScreenedObjectPosition(
                    norad_id=nid,
                    name=obj.record.name,
                    position_km=[round(float(x), 3) for x in obj.positions_km[0]],
                    altitude_km=round(float(np.linalg.norm(obj.positions_km[0]) - config.EARTH_RADIUS_KM), 2),
                )
                for nid, obj in propagated.items()
                if not np.any(np.isnan(obj.positions_km[0]))
            ],
            positions_timestamp_iso=start.isoformat(),
        )
        history.save_screening_run(resp, selected, db_path=db_path)

        created_cnt, updated_cnt, email_status = _process_alerts_and_notifications(
            watchlist=watchlist,
            run_id=run_id,
            job_id=job_id,
            events=scored,
            now_iso=start.isoformat(),
            db_path=db_path,
        )

        with closing(_connect(db_path)) as conn, conn:
            conn.execute(
                """
                UPDATE watchlists
                   SET last_run_id = ?, last_screened_at_iso = ?, next_run_at_iso = ?,
                       last_status = 'COMPLETED', last_error = NULL, updated_at_iso = ?
                 WHERE watchlist_id = ?
                """,
                (run_id, start.isoformat(), next_run_iso, start.isoformat(), watchlist.watchlist_id),
            )

        updated_wl = get_watchlist(watchlist.watchlist_id, owner_scope=watchlist.owner_scope, db_path=db_path)
        return WatchlistScreeningResult(
            watchlist=updated_wl or watchlist,
            run_id=run_id,
            job_id=job_id,
            events_detected=len(scored),
            alerts_created=created_cnt,
            alerts_updated=updated_cnt,
            email_delivery_status=email_status,
            provenance=provenance,
        )
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        logger.error("Watchlist screening failed", extra={"error_type": type(exc).__name__})
        with closing(_connect(db_path)) as conn, conn:
            conn.execute(
                """
                UPDATE watchlists
                   SET last_status = 'FAILED', last_error = ?, next_run_at_iso = ?, updated_at_iso = ?
                 WHERE watchlist_id = ?
                """,
                (err_msg[:400], next_run_iso, start.isoformat(), watchlist.watchlist_id),
            )
        raise


def _process_alerts_and_notifications(
    *,
    watchlist: WatchlistRecord,
    run_id: str,
    job_id: Optional[str],
    events: List[ConjunctionEvent],
    now_iso: str,
    db_path: Optional[Path] = None,
) -> Tuple[int, int, str]:
    created = 0
    updated = 0
    email_status = (
        "DISABLED — CONFIGURATION REQUIRED"
        if "EMAIL" in watchlist.notification_channels and not _smtp_configured()
        else ("NOT_REQUESTED" if "EMAIL" not in watchlist.notification_channels else "PENDING")
    )

    with closing(_connect(db_path)) as conn, conn:
        for ev in events:
            if ev.risk_score < watchlist.risk_alert_threshold:
                continue
            dkey = _dedup_key(watchlist.watchlist_id, ev.norad_id_a, ev.norad_id_b, ev.closest_approach_iso)
            existing = conn.execute(
                """
                SELECT * FROM monitoring_alerts
                 WHERE owner_scope = ? AND dedup_key = ? AND state IN ('NEW', 'ACKNOWLEDGED')
                """,
                (watchlist.owner_scope, dkey),
            ).fetchone()

            pc_val = ev.probability.collision_probability if ev.probability else None
            ep_a = ev.provenance.tle_epoch_a_iso if ev.provenance else None
            ep_b = ev.provenance.tle_epoch_b_iso if ev.provenance else None
            src = ev.provenance.data_source if ev.provenance else "unknown"
            mode = ev.provenance.mode if ev.provenance else "UNKNOWN"

            if existing is not None:
                miss_changed = abs(float(existing["miss_distance_km"]) - ev.miss_distance_km) >= 0.05
                risk_changed = abs(float(existing["risk_score"]) - ev.risk_score) >= 1.0
                if miss_changed or risk_changed:
                    conn.execute(
                        """
                        UPDATE monitoring_alerts
                           SET run_id = ?, job_id = ?, tca_iso = ?, miss_distance_km = ?,
                               risk_score = ?, collision_probability = ?,
                               occurrence_count = occurrence_count + 1, updated_at_iso = ?
                         WHERE alert_id = ?
                        """,
                        (
                            run_id,
                            job_id,
                            ev.closest_approach_iso,
                            ev.miss_distance_km,
                            ev.risk_score,
                            pc_val,
                            now_iso,
                            existing["alert_id"],
                        ),
                    )
                    updated += 1
                continue

            alert_id = str(uuid.uuid4())
            notif_summary = "IN_APP_DELIVERED"
            conn.execute(
                """
                INSERT INTO monitoring_alerts (
                    alert_id, owner_scope, watchlist_id, run_id, job_id, dedup_key,
                    norad_id_a, norad_id_b, object_a, object_b, tca_iso,
                    miss_distance_km, risk_score, collision_probability,
                    alert_threshold_used, data_source, mode, tle_epoch_a_iso,
                    tle_epoch_b_iso, state, notification_status, occurrence_count,
                    created_at_iso, updated_at_iso
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW', ?, 1, ?, ?)
                """,
                (
                    alert_id,
                    watchlist.owner_scope,
                    watchlist.watchlist_id,
                    run_id,
                    job_id,
                    dkey,
                    ev.norad_id_a,
                    ev.norad_id_b,
                    ev.object_a,
                    ev.object_b,
                    ev.closest_approach_iso,
                    ev.miss_distance_km,
                    ev.risk_score,
                    pc_val,
                    watchlist.risk_alert_threshold,
                    src,
                    mode,
                    ep_a,
                    ep_b,
                    notif_summary,
                    now_iso,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO alert_audit_log (alert_id, owner_scope, old_state, new_state, note, changed_at_iso)
                VALUES (?, ?, NULL, 'NEW', ?, ?)
                """,
                (alert_id, watchlist.owner_scope, f"Geometric risk {ev.risk_score} >= threshold {watchlist.risk_alert_threshold}", now_iso),
            )
            msg_text = (
                f"[{mode}] Watchlist '{watchlist.name}': {ev.object_a} ({ev.norad_id_a}) x "
                f"{ev.object_b} ({ev.norad_id_b}) miss={ev.miss_distance_km:.3f} km, "
                f"risk={ev.risk_score:.1f}/100, TCA={ev.closest_approach_iso}. "
                f"Pc={'UNAVAILABLE' if pc_val is None else f'{pc_val:.3e}'}. Not flight-ready."
            )
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, owner_scope, alert_id, watchlist_id, channel,
                    status, attempts, max_attempts, last_error, message,
                    created_at_iso, updated_at_iso
                ) VALUES (?, ?, ?, ?, 'IN_APP', 'DELIVERED', 1, 1, NULL, ?, ?, ?)
                """,
                (str(uuid.uuid4()), watchlist.owner_scope, alert_id, watchlist.watchlist_id, msg_text, now_iso, now_iso),
            )
            if "EMAIL" in watchlist.notification_channels:
                em_status, em_err = _dispatch_email_if_configured(
                    subject=f"[OrbitGuard {mode}] Conjunction Alert: {ev.object_a} x {ev.object_b}",
                    body=msg_text,
                )
                email_status = em_status if em_status == "DELIVERED" else (em_err or em_status)
                conn.execute(
                    """
                    INSERT INTO notifications (
                        notification_id, owner_scope, alert_id, watchlist_id, channel,
                        status, attempts, max_attempts, last_error, message,
                        created_at_iso, updated_at_iso
                    ) VALUES (?, ?, ?, ?, 'EMAIL', ?, ?, 3, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        watchlist.owner_scope,
                        alert_id,
                        watchlist.watchlist_id,
                        em_status,
                        0 if em_status == "DISABLED" else 3,
                        em_err,
                        msg_text,
                        now_iso,
                        now_iso,
                    ),
                )
            created += 1

    return created, updated, email_status


def list_alerts(
    owner_scope: str = "default",
    watchlist_id: Optional[str] = None,
    state: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> List[MonitoringAlertRecord]:
    _ensure_migrated(db_path)
    clauses = ["owner_scope = ?"]
    params: List[object] = [owner_scope]
    if watchlist_id:
        clauses.append("watchlist_id = ?")
        params.append(watchlist_id)
    if state:
        clauses.append("state = ?")
        params.append(state.upper())
    params.append(max(1, min(limit, 500)))
    sql = f"SELECT * FROM monitoring_alerts WHERE {' AND '.join(clauses)} ORDER BY updated_at_iso DESC LIMIT ?"
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [
        MonitoringAlertRecord(
            alert_id=r["alert_id"],
            owner_scope=r["owner_scope"],
            watchlist_id=r["watchlist_id"],
            run_id=r["run_id"],
            job_id=r["job_id"],
            norad_id_a=r["norad_id_a"],
            norad_id_b=r["norad_id_b"],
            object_a=r["object_a"],
            object_b=r["object_b"],
            tca_iso=r["tca_iso"],
            miss_distance_km=float(r["miss_distance_km"]),
            risk_score=float(r["risk_score"]),
            collision_probability=r["collision_probability"],
            alert_threshold_used=float(r["alert_threshold_used"]),
            data_source=r["data_source"],
            mode=r["mode"],
            tle_epoch_a_iso=r["tle_epoch_a_iso"],
            tle_epoch_b_iso=r["tle_epoch_b_iso"],
            state=r["state"],
            notification_status=r["notification_status"],
            occurrence_count=int(r["occurrence_count"]),
            created_at_iso=r["created_at_iso"],
            updated_at_iso=r["updated_at_iso"],
        )
        for r in rows
    ]


def update_alert_state(
    alert_id: str,
    new_state: str,
    owner_scope: str = "default",
    note: Optional[str] = None,
    now: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> Optional[MonitoringAlertRecord]:
    _ensure_migrated(db_path)
    st = new_state.strip().upper()
    if st not in _VALID_ALERT_STATES:
        raise ValueError(f"Unsupported alert state '{new_state}'.")
    ts = (now or datetime.now(timezone.utc)).isoformat()
    with closing(_connect(db_path)) as conn, conn:
        row = conn.execute(
            "SELECT * FROM monitoring_alerts WHERE alert_id = ? AND owner_scope = ?",
            (alert_id, owner_scope),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE monitoring_alerts SET state = ?, updated_at_iso = ? WHERE alert_id = ?",
            (st, ts, alert_id),
        )
        conn.execute(
            """
            INSERT INTO alert_audit_log (alert_id, owner_scope, old_state, new_state, note, changed_at_iso)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (alert_id, owner_scope, row["state"], st, note, ts),
        )
    alerts = list_alerts(owner_scope=owner_scope, limit=500, db_path=db_path)
    return next((a for a in alerts if a.alert_id == alert_id), None)


def list_notifications(
    owner_scope: str = "default",
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> List[NotificationRecord]:
    _ensure_migrated(db_path)
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM notifications
             WHERE owner_scope = ?
             ORDER BY created_at_iso DESC
             LIMIT ?
            """,
            (owner_scope, max(1, min(limit, 500))),
        ).fetchall()
    return [
        NotificationRecord(
            notification_id=r["notification_id"],
            owner_scope=r["owner_scope"],
            alert_id=r["alert_id"],
            watchlist_id=r["watchlist_id"],
            channel=r["channel"],
            status=r["status"],
            attempts=int(r["attempts"]),
            max_attempts=int(r["max_attempts"]),
            last_error=r["last_error"],
            message=r["message"],
            created_at_iso=r["created_at_iso"],
            updated_at_iso=r["updated_at_iso"],
        )
        for r in rows
    ]
