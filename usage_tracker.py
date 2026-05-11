import sqlite3
import json
from datetime import datetime, date, timedelta
from dataclasses import dataclass
from typing import Optional

from config import APP_DIR, DB_PATH


# ── Data classes ──────────────────────────────────────────────────

@dataclass
class BalanceSnapshot:
    id: Optional[int]
    timestamp: str
    currency: str
    total_balance: float
    granted_balance: float
    topped_up_balance: float


@dataclass
class DailyUsage:
    date: str
    currency: str
    balance_start: float
    balance_end: float
    cost: float
    estimated_tokens: float


# ── Connection ────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


# ── Init ──────────────────────────────────────────────────────────

def init_db() -> None:
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS balance_snapshots (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp         TEXT NOT NULL,
            currency          TEXT NOT NULL,
            total_balance     REAL NOT NULL,
            granted_balance   REAL NOT NULL,
            topped_up_balance REAL NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_snap_ts ON balance_snapshots(timestamp)")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS usage_records (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            model             TEXT NOT NULL,
            prompt_tokens     INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens      INTEGER NOT NULL DEFAULT 0,
            cached_tokens     INTEGER NOT NULL DEFAULT 0,
            reasoning_tokens  INTEGER NOT NULL DEFAULT 0,
            prompt_cost       REAL NOT NULL DEFAULT 0.0,
            completion_cost   REAL NOT NULL DEFAULT 0.0,
            total_cost        REAL NOT NULL DEFAULT 0.0,
            duration_ms       INTEGER,
            streamed          INTEGER NOT NULL DEFAULT 0,
            status_code       INTEGER,
            error_message     TEXT,
            request_preview   TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage_records(created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_usage_model ON usage_records(model)")
    conn.commit()
    conn.close()


# ── Balance snapshots ─────────────────────────────────────────────

def record_snapshot(currency: str, total_balance: float,
                    granted_balance: float, topped_up_balance: float) -> None:
    now = datetime.now().isoformat()
    conn = _get_conn()
    conn.execute(
        "INSERT INTO balance_snapshots (timestamp, currency, total_balance, granted_balance, topped_up_balance) "
        "VALUES (?, ?, ?, ?, ?)",
        (now, currency, total_balance, granted_balance, topped_up_balance),
    )
    conn.commit()
    conn.close()


def get_latest_snapshot(currency: str = "CNY") -> Optional[BalanceSnapshot]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM balance_snapshots WHERE currency = ? ORDER BY timestamp DESC LIMIT 1",
        (currency,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return BalanceSnapshot(
        id=row["id"], timestamp=row["timestamp"], currency=row["currency"],
        total_balance=row["total_balance"], granted_balance=row["granted_balance"],
        topped_up_balance=row["topped_up_balance"],
    )


def get_snapshots_since(since: str, currency: str = "CNY") -> list[BalanceSnapshot]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM balance_snapshots WHERE currency = ? AND timestamp >= ? ORDER BY timestamp ASC",
        (currency, since),
    ).fetchall()
    conn.close()
    return [
        BalanceSnapshot(
            id=r["id"], timestamp=r["timestamp"], currency=r["currency"],
            total_balance=r["total_balance"], granted_balance=r["granted_balance"],
            topped_up_balance=r["topped_up_balance"],
        )
        for r in rows
    ]


def get_daily_usage(days: int = 7, currency: str = "CNY") -> list[DailyUsage]:
    today = date.today()
    result = []
    conn = _get_conn()

    for i in range(days):
        target = today - timedelta(days=i)
        day_start = datetime(target.year, target.month, target.day).isoformat()
        day_end = datetime(target.year, target.month, target.day, 23, 59, 59).isoformat()

        first_row = conn.execute(
            "SELECT total_balance FROM balance_snapshots "
            "WHERE currency = ? AND timestamp >= ? AND timestamp <= ? "
            "ORDER BY timestamp ASC LIMIT 1",
            (currency, day_start, day_end),
        ).fetchone()

        last_row = conn.execute(
            "SELECT total_balance FROM balance_snapshots "
            "WHERE currency = ? AND timestamp >= ? AND timestamp <= ? "
            "ORDER BY timestamp DESC LIMIT 1",
            (currency, day_start, day_end),
        ).fetchone()

        if first_row and last_row:
            bal_start = first_row["total_balance"]
            bal_end = last_row["total_balance"]
            cost = max(0, bal_start - bal_end)
            avg_price = 0.21 / 1_000_000
            est_tokens = cost / avg_price if avg_price > 0 else 0
            result.append(DailyUsage(
                date=target.isoformat(), currency=currency,
                balance_start=bal_start, balance_end=bal_end,
                cost=cost, estimated_tokens=est_tokens,
            ))

    conn.close()
    result.reverse()
    return result


def get_today_usage(currency: str = "CNY") -> Optional[DailyUsage]:
    usages = get_daily_usage(days=1, currency=currency)
    return usages[0] if usages else None


# ── Proxy usage records ───────────────────────────────────────────

def save_usage_record(record: dict) -> int:
    cols = ", ".join(record.keys())
    placeholders = ", ".join("?" * len(record))
    conn = _get_conn()
    cursor = conn.execute(
        f"INSERT INTO usage_records ({cols}) VALUES ({placeholders})",
        list(record.values()),
    )
    conn.commit()
    rowid = cursor.lastrowid
    conn.close()
    return rowid


def get_usage_summary() -> dict:
    conn = _get_conn()
    row = conn.execute("""
        SELECT
            COALESCE(SUM(total_tokens), 0)   AS total_tokens,
            COALESCE(SUM(total_cost), 0)     AS total_cost,
            COUNT(*)                          AS total_requests,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN total_tokens ELSE 0 END), 0) AS today_tokens,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN total_cost ELSE 0 END), 0)   AS today_cost,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN 1 ELSE 0 END), 0)           AS today_requests
        FROM usage_records WHERE status_code = 200
    """).fetchone()
    conn.close()
    return dict(row) if row else {}


def get_usage_history(limit: int = 50) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM usage_records ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_daily_usage_from_records(days: int = 7) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT date(created_at) AS date, SUM(total_cost) AS cost,
               SUM(total_tokens) AS tokens, COUNT(*) AS requests,
               MAX(total_tokens) AS max_tokens, MIN(total_tokens) AS min_tokens
        FROM usage_records
        WHERE status_code = 200 AND date(created_at) >= date('now', ? || ' days', 'localtime')
        GROUP BY date(created_at) ORDER BY date ASC
    """, (str(-days),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_per_model_stats(days: int = 30) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT model,
               SUM(total_tokens) AS total_tokens,
               ROUND(SUM(total_cost), 6) AS total_cost,
               COUNT(*) AS requests,
               ROUND(SUM(total_tokens) * 1.0 / ?, 0) AS daily_avg_tokens
        FROM usage_records
        WHERE status_code = 200 AND date(created_at) >= date('now', ? || ' days', 'localtime')
        GROUP BY model
        ORDER BY total_tokens DESC
    """, (float(days), str(-days))).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_monthly_summary() -> dict:
    conn = _get_conn()
    row = conn.execute("""
        SELECT
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','start of month','localtime') THEN total_tokens ELSE 0 END), 0) AS month_tokens,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','start of month','localtime') THEN total_cost ELSE 0 END), 0)   AS month_cost,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','start of month','localtime') THEN 1 ELSE 0 END), 0)           AS month_requests
        FROM usage_records WHERE status_code = 200
    """).fetchone()
    conn.close()
    return dict(row) if row else {}


# ── Web dashboard query wrappers ──────────────────────────────────

def get_summary() -> dict:
    conn = _get_conn()
    row = conn.execute("""
        SELECT
            COALESCE(SUM(total_tokens), 0)   AS total_tokens,
            COALESCE(SUM(total_cost), 0)     AS total_cost,
            COUNT(*)                          AS total_requests,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN total_tokens ELSE 0 END), 0)   AS today_tokens,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN total_cost ELSE 0 END), 0)     AS today_cost,
            COALESCE(SUM(CASE WHEN date(created_at) = date('now','localtime') THEN 1 ELSE 0 END), 0)             AS today_requests,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-7 days','localtime') THEN total_tokens ELSE 0 END), 0)   AS week_tokens,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-7 days','localtime') THEN total_cost ELSE 0 END), 0)     AS week_cost,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-7 days','localtime') THEN 1 ELSE 0 END), 0)             AS week_requests,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-30 days','localtime') THEN total_tokens ELSE 0 END), 0)  AS month_tokens,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-30 days','localtime') THEN total_cost ELSE 0 END), 0)    AS month_cost,
            COALESCE(SUM(CASE WHEN date(created_at) >= date('now','-30 days','localtime') THEN 1 ELSE 0 END), 0)            AS month_requests,
            COALESCE(SUM(prompt_tokens), 0)     AS total_prompt_tokens,
            COALESCE(SUM(completion_tokens), 0) AS total_completion_tokens,
            COALESCE(SUM(cached_tokens), 0)     AS total_cached_tokens,
            COALESCE(SUM(reasoning_tokens), 0)  AS total_reasoning_tokens
        FROM usage_records WHERE status_code = 200
    """).fetchone()
    conn.close()
    return dict(row) if row else {}


# Alias for web API compatibility
def get_by_model(days: int = 30) -> list:
    return get_per_model_stats(days)


def get_history(page: int = 1, limit: int = 50) -> dict:
    """Returns paginated history for web dashboard."""
    offset = (page - 1) * limit
    conn = _get_conn()
    count_row = conn.execute("SELECT COUNT(*) AS total FROM usage_records").fetchone()
    total = count_row["total"]
    rows = conn.execute("""
        SELECT id, created_at, model, prompt_tokens, completion_tokens,
               total_tokens, cached_tokens, reasoning_tokens, total_cost,
               duration_ms, streamed, status_code, error_message, request_preview
        FROM usage_records ORDER BY created_at DESC LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    conn.close()
    return {"total": total, "page": page, "page_size": limit, "records": [dict(r) for r in rows]}
