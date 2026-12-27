# OrbitGuard — Final Database and Monitoring Audit

## 1. SQLite Persistence & Migrations (`migrations.py`, `jobs_store.py`, `history.py`)
- Versioned SQLite migrations in WAL mode with atomic rollback on failure (`test_sqlite_migrations_idempotent_and_preserve_legacy_data`, `test_failed_migration_rolls_back_atomically`).
- Durable background screening jobs with restart recovery (`test_durable_job_persistence_and_restart_recovery`).
- Real historical screening runs, TLE snapshots, and maneuver evaluations persist across restarts without synthetic history generation.

## 2. Monitoring & Single-Process Scheduler (`monitoring.py`, `scheduler.py`)
- Persistent watchlists, due-schedule execution, missed-run catchup, failure resilience, alert deduplication (normalized unordered pairs + TCA bucket), and alert lifecycle (`NEW` → `ACK` → `RESOLVED` / `DISMISSED`).
- **Explicit Limitation**: Single-process scheduler only; distributed multi-worker scheduling is not implemented.
