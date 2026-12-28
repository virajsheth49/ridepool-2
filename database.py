"""
database.py — Normalized SQLite DBMS Layer for RidePool.

Tables (3NF/BCNF):
- settings: matching rules (max detour %, max time difference)
- drivers: driver offers with vehicle & seat constraints
- ride_requests: rider requests linked to drivers via FOREIGN KEY
- rejected_pairs: remembers declined (request, driver) pairs
- audit_log: tracks actions automatically via SQLite triggers & app logging

Also defines:
- View: v_confirmed_rides (joins accepted ride_requests with drivers)
- Triggers: trg_driver_insert_audit, trg_request_status_audit
- Transactions: explicit BEGIN / COMMIT / ROLLBACK / SAVEPOINT
"""

import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "ridepool.db")


def get_connection() -> sqlite3.Connection:
    """Create SQLite connection with foreign keys enabled and dict-like rows."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_transaction(conn: sqlite3.Connection):
    """Explicit SQL transaction context manager (BEGIN / COMMIT / ROLLBACK)."""
    conn.execute("BEGIN")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def init_db() -> None:
    """Create normalized tables, view, and audit triggers if they do not exist."""
    conn = get_connection()
    try:
        conn.executescript("""
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                max_detour_pct INTEGER NOT NULL DEFAULT 30
                    CHECK (max_detour_pct BETWEEN 5 AND 60),
                max_time_diff INTEGER NOT NULL DEFAULT 25
                    CHECK (max_time_diff BETWEEN 5 AND 90),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS drivers (
                driver_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                car_name TEXT NOT NULL,
                plate TEXT NOT NULL UNIQUE,
                start_place TEXT NOT NULL,
                end_place TEXT NOT NULL,
                start_lat REAL NOT NULL,
                start_lon REAL NOT NULL,
                end_lat REAL NOT NULL,
                end_lon REAL NOT NULL,
                departure_time TEXT NOT NULL,
                total_seats INTEGER NOT NULL CHECK (total_seats BETWEEN 1 AND 6),
                seats_left INTEGER NOT NULL CHECK (seats_left >= 0 AND seats_left <= total_seats),
                solo_km REAL NOT NULL CHECK (solo_km >= 0),
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS ride_requests (
                request_id TEXT PRIMARY KEY,
                rider_name TEXT NOT NULL,
                seats_needed INTEGER NOT NULL DEFAULT 1 CHECK (seats_needed BETWEEN 1 AND 6),
                start_place TEXT NOT NULL,
                end_place TEXT NOT NULL,
                start_lat REAL NOT NULL,
                start_lon REAL NOT NULL,
                end_lat REAL NOT NULL,
                end_lon REAL NOT NULL,
                departure_time TEXT NOT NULL,
                solo_km REAL NOT NULL CHECK (solo_km >= 0),
                status TEXT NOT NULL CHECK (
                    status IN ('Accepted', 'Waiting', 'No Match', 'Rejected', 'Cancelled')
                ),
                driver_id TEXT REFERENCES drivers(driver_id) ON DELETE SET NULL,
                shared_km REAL NOT NULL DEFAULT 0,
                detour_km REAL NOT NULL DEFAULT 0,
                detour_pct REAL NOT NULL DEFAULT 0,
                saved_km REAL NOT NULL DEFAULT 0,
                money_saved REAL NOT NULL DEFAULT 0,
                co2_saved REAL NOT NULL DEFAULT 0,
                rider_cost_before REAL NOT NULL DEFAULT 0,
                rider_cost_after REAL NOT NULL DEFAULT 0,
                rider_profit REAL NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS rejected_pairs (
                request_id TEXT NOT NULL REFERENCES ride_requests(request_id) ON DELETE CASCADE,
                driver_id TEXT NOT NULL REFERENCES drivers(driver_id) ON DELETE CASCADE,
                rejected_at TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (request_id, driver_id)
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL DEFAULT (datetime('now')),
                action TEXT NOT NULL,
                ref_id TEXT DEFAULT '',
                details TEXT NOT NULL
            );

            DROP VIEW IF EXISTS v_confirmed_rides;
            CREATE VIEW v_confirmed_rides AS
            SELECT
                r.request_id,
                d.driver_id,
                d.name AS driver_name,
                d.car_name,
                d.plate,
                d.start_place || ' → ' || d.end_place AS driver_route,
                r.rider_name,
                r.start_place || ' → ' || r.end_place AS rider_route,
                r.departure_time,
                r.seats_needed,
                d.solo_km AS driver_solo_km,
                r.solo_km AS rider_solo_km,
                r.shared_km,
                r.detour_km,
                r.detour_pct,
                r.saved_km,
                r.money_saved,
                r.co2_saved,
                r.rider_cost_before,
                r.rider_cost_after,
                r.rider_profit
            FROM ride_requests r
            INNER JOIN drivers d ON r.driver_id = d.driver_id
            WHERE r.status = 'Accepted';

            DROP TRIGGER IF EXISTS trg_driver_insert_audit;
            CREATE TRIGGER trg_driver_insert_audit
            AFTER INSERT ON drivers
            BEGIN
                INSERT INTO audit_log (action, ref_id, details)
                VALUES (
                    'ADD_DRIVER',
                    NEW.driver_id,
                    NEW.name || ' offered ' || NEW.car_name || ' (' || NEW.plate || '): ' ||
                    NEW.start_place || ' → ' || NEW.end_place || ' @ ' || NEW.departure_time
                );
            END;

            DROP TRIGGER IF EXISTS trg_request_status_audit;
            CREATE TRIGGER trg_request_status_audit
            AFTER UPDATE OF status ON ride_requests
            WHEN OLD.status != NEW.status
            BEGIN
                INSERT INTO audit_log (action, ref_id, details)
                VALUES (
                    'STATUS_' || UPPER(REPLACE(NEW.status, ' ', '_')),
                    NEW.request_id,
                    NEW.rider_name || ': ' || OLD.status || ' → ' || NEW.status ||
                    CASE WHEN NEW.driver_id IS NOT NULL THEN ' (Driver ' || NEW.driver_id || ')' ELSE '' END
                );
            END;
        """)
        conn.execute(
            "INSERT OR IGNORE INTO settings (id, max_detour_pct, max_time_diff) VALUES (1, 30, 25)"
        )
        conn.commit()
    finally:
        conn.close()


def log_audit(conn: sqlite3.Connection, action: str, ref_id: str, details: str) -> None:
    """Insert an entry into audit_log."""
    conn.execute(
        "INSERT INTO audit_log (action, ref_id, details) VALUES (?, ?, ?)",
        (action.upper(), str(ref_id or ""), details),
    )


def get_settings(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT max_detour_pct, max_time_diff FROM settings WHERE id = 1").fetchone()
    if row is None:
        return {"max_detour_pct": 30, "max_time_diff": 25}
    return {"max_detour_pct": int(row["max_detour_pct"]), "max_time_diff": int(row["max_time_diff"])}


def fetch_all_drivers(conn: sqlite3.Connection) -> list:
    rows = conn.execute("SELECT * FROM drivers ORDER BY departure_time ASC, driver_id ASC").fetchall()
    return [dict(r) for r in rows]


def fetch_all_requests(conn: sqlite3.Connection) -> list:
    rows = conn.execute("SELECT * FROM ride_requests ORDER BY request_id ASC").fetchall()
    return [dict(r) for r in rows]


def fetch_rejected_pairs(conn: sqlite3.Connection) -> set:
    rows = conn.execute("SELECT request_id, driver_id FROM rejected_pairs").fetchall()
    return {(r["request_id"], r["driver_id"]) for r in rows}


def fetch_confirmed_rides_view(conn: sqlite3.Connection) -> list:
    rows = conn.execute("SELECT * FROM v_confirmed_rides ORDER BY request_id ASC").fetchall()
    return [dict(r) for r in rows]


def fetch_audit_log(conn: sqlite3.Connection, limit: int = 50) -> list:
    rows = conn.execute(
        "SELECT log_id, timestamp, action, ref_id, details FROM audit_log "
        "ORDER BY log_id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def next_id(conn: sqlite3.Connection, table: str, id_col: str, prefix: str) -> str:
    """Generate sequential ID like D1, D2, ... or R1, R2, ..."""
    rows = conn.execute(f"SELECT {id_col} FROM {table}").fetchall()
    max_num = 0
    for r in rows:
        raw = str(r[0])
        if raw.startswith(prefix) and raw[len(prefix):].isdigit():
            max_num = max(max_num, int(raw[len(prefix):]))
    return f"{prefix}{max_num + 1}"


def delete_driver(conn: sqlite3.Connection, driver_id: str) -> str:
    """
    Delete a single driver inside a transaction.
    Any Waiting/Accepted ride requests assigned to this driver are reset to 'No Match'.
    """
    drv = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
    if drv is None:
        return ""
    with db_transaction(conn):
        conn.execute(
            """
            UPDATE ride_requests
            SET status = 'No Match',
                driver_id = NULL,
                shared_km = 0,
                detour_km = 0,
                detour_pct = 0,
                saved_km = 0,
                money_saved = 0,
                co2_saved = 0,
                rider_cost_before = 0,
                rider_cost_after = 0,
                rider_profit = 0,
                note = ?
            WHERE driver_id = ? AND status IN ('Accepted', 'Waiting')
            """,
            (f"Assigned driver {drv['name']} was removed.", driver_id),
        )
        conn.execute("DELETE FROM drivers WHERE driver_id = ?", (driver_id,))
        log_audit(conn, "DELETE_DRIVER", driver_id, f"Removed driver {drv['name']} ({drv['plate']}).")
    return drv["name"]


def delete_request(conn: sqlite3.Connection, request_id: str) -> str:
    """
    Delete a single ride request inside a transaction.
    Restores seats_left to the assigned driver if the deleted request was Accepted.
    """
    req = conn.execute("SELECT * FROM ride_requests WHERE request_id = ?", (request_id,)).fetchone()
    if req is None:
        return ""
    with db_transaction(conn):
        if req["status"] == "Accepted" and req["driver_id"]:
            conn.execute(
                "UPDATE drivers SET seats_left = MIN(total_seats, seats_left + ?) WHERE driver_id = ?",
                (req["seats_needed"], req["driver_id"]),
            )
        conn.execute("DELETE FROM ride_requests WHERE request_id = ?", (request_id,))
        log_audit(
            conn,
            "DELETE_REQUEST",
            request_id,
            f"Deleted request for {req['rider_name']} ({req['start_place']} → {req['end_place']}).",
        )
    return req["rider_name"]
