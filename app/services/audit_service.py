from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_CATEGORIES = ("access", "activity", "security")


@dataclass
class AuditEntry:
    id: int
    timestamp: str
    category: str
    action: str
    actor: str
    target: str
    status: str
    ip_address: str
    details: str


class AuditService:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    target TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'success',
                    ip_address TEXT NOT NULL DEFAULT '',
                    details TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_logs (timestamp DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_category ON audit_logs (category)"
            )
            conn.commit()

    def record(
        self,
        *,
        category: str,
        action: str,
        actor: str = "system",
        target: str = "",
        status: str = "success",
        ip_address: str = "",
        details: str = "",
    ) -> AuditEntry:
        self.init_db()
        cat = category if category in ALLOWED_CATEGORIES else "activity"
        ts = datetime.now(timezone.utc).isoformat()
        clean_actor = (actor or "system").strip()[:64]
        clean_target = (target or "").strip()[:200]
        clean_ip = (ip_address or "").strip()[:64]
        clean_details = (details or "").strip()[:500]
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_logs (timestamp, category, action, actor, target, status, ip_address, details)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, cat, action.strip()[:64], clean_actor, clean_target, status.strip()[:24], clean_ip, clean_details),
            )
            conn.commit()
            row_id = int(cur.lastrowid)
        return AuditEntry(
            id=row_id,
            timestamp=ts,
            category=cat,
            action=action.strip()[:64],
            actor=clean_actor,
            target=clean_target,
            status=status.strip()[:24],
            ip_address=clean_ip,
            details=clean_details,
        )

    def list_logs(
        self,
        *,
        category: str | None = None,
        actor: str | None = None,
        query: str | None = None,
        limit: int = 100,
    ) -> list[AuditEntry]:
        self.init_db()
        safe_limit = max(1, min(500, int(limit)))
        clauses: list[str] = []
        params: list[object] = []

        if category and category in ALLOWED_CATEGORIES:
            clauses.append("category = ?")
            params.append(category)
        if actor and actor.strip():
            clauses.append("LOWER(actor) LIKE ?")
            params.append(f"%{actor.strip().lower()}%")
        if query and query.strip():
            q = f"%{query.strip().lower()}%"
            clauses.append(
                "(LOWER(action) LIKE ? OR LOWER(target) LIKE ? OR LOWER(details) LIKE ? OR LOWER(actor) LIKE ?)"
            )
            params.extend([q, q, q, q])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT id, timestamp, category, action, actor, target, status, ip_address, details "
            f"FROM audit_logs {where_sql} ORDER BY id DESC LIMIT ?"
        )
        params.append(safe_limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            AuditEntry(
                id=int(row["id"]),
                timestamp=str(row["timestamp"]),
                category=str(row["category"]),
                action=str(row["action"]),
                actor=str(row["actor"]),
                target=str(row["target"]),
                status=str(row["status"]),
                ip_address=str(row["ip_address"]),
                details=str(row["details"]),
            )
            for row in rows
        ]

    def summary(self) -> dict[str, int]:
        self.init_db()
        counts = {"total": 0, "access": 0, "activity": 0, "security": 0}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM audit_logs GROUP BY category"
            ).fetchall()
        for row in rows:
            cat = str(row["category"])
            cnt = int(row["cnt"])
            counts["total"] += cnt
            if cat in counts:
                counts[cat] = cnt
        return counts
