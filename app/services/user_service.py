from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.auth import hash_password, verify_password_hash

USERNAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,31}$")
ALLOWED_ROLES = ("admin", "operator", "viewer")
MIN_PASSWORD_LENGTH = 8


class UserError(ValueError):
    pass


@dataclass
class UserRecord:
    id: int
    username: str
    role: str
    is_active: bool
    created_at: str
    created_by: str
    last_login_at: str | None = None


class UserService:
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
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'operator',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL DEFAULT 'system',
                    last_login_at TEXT
                )
                """
            )
            conn.commit()

    def ensure_admin(self, username: str, password: str) -> bool:
        """Cria o usuário administrador inicial apenas se a tabela estiver vazia."""
        self.init_db()
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count > 0:
                return False
            now = datetime.now(timezone.utc).isoformat()
            pw_hash = hash_password(password)
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, created_at, created_by)
                VALUES (?, ?, 'admin', 1, ?, 'system')
                """,
                (username.strip(), pw_hash, now),
            )
            conn.commit()
            return True

    def _row_to_record(self, row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            id=int(row["id"]),
            username=str(row["username"]),
            role=str(row["role"]),
            is_active=bool(row["is_active"]),
            created_at=str(row["created_at"]),
            created_by=str(row["created_by"]),
            last_login_at=str(row["last_login_at"]) if row["last_login_at"] else None,
        )

    def get_by_username(self, username: str) -> UserRecord | None:
        self.init_db()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, is_active, created_at, created_by, last_login_at "
                "FROM users WHERE username = ?",
                (username.strip(),),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def get_by_id(self, user_id: int) -> UserRecord | None:
        self.init_db()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, is_active, created_at, created_by, last_login_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_users(self) -> list[UserRecord]:
        self.init_db()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, username, role, is_active, created_at, created_by, last_login_at "
                "FROM users ORDER BY id ASC"
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def authenticate(self, username: str, password: str) -> UserRecord | None:
        self.init_db()
        uname = username.strip()
        if not uname or not password:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, role, is_active, created_at, created_by, last_login_at "
                "FROM users WHERE username = ?",
                (uname,),
            ).fetchone()
            if not row or not bool(row["is_active"]):
                return None
            if not verify_password_hash(password, str(row["password_hash"])):
                return None
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (now, int(row["id"])),
            )
            conn.commit()
            return UserRecord(
                id=int(row["id"]),
                username=str(row["username"]),
                role=str(row["role"]),
                is_active=True,
                created_at=str(row["created_at"]),
                created_by=str(row["created_by"]),
                last_login_at=now,
            )

    def create_user(
        self,
        username: str,
        password: str,
        role: str = "operator",
        created_by: str = "system",
    ) -> UserRecord:
        self.init_db()
        uname = username.strip()
        if not USERNAME_RE.match(uname):
            raise UserError(
                "Nome de usuário inválido. Use de 3 a 32 caracteres (letras, números, '.', '_' ou '-')."
            )
        if len(password) < MIN_PASSWORD_LENGTH:
            raise UserError(f"A senha deve ter pelo menos {MIN_PASSWORD_LENGTH} caracteres.")
        normalized_role = role.strip().lower()
        if normalized_role not in ALLOWED_ROLES:
            raise UserError(f"Perfil inválido: '{role}'. Use admin, operator ou viewer.")

        now = datetime.now(timezone.utc).isoformat()
        pw_hash = hash_password(password)
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, is_active, created_at, created_by)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (uname, pw_hash, normalized_role, now, created_by),
                )
                conn.commit()
                new_id = int(cur.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise UserError(f"O usuário '{uname}' já existe.") from exc

        return UserRecord(
            id=new_id,
            username=uname,
            role=normalized_role,
            is_active=True,
            created_at=now,
            created_by=created_by,
            last_login_at=None,
        )

    def toggle_active(self, user_id: int, actor: str) -> UserRecord:
        self.init_db()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, is_active, created_at, created_by, last_login_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                raise UserError("Usuário não encontrado.")
            target_username = str(row["username"])
            currently_active = bool(row["is_active"])
            if currently_active and target_username.lower() == actor.strip().lower():
                raise UserError("Você não pode desativar o próprio usuário em uso.")
            if currently_active and str(row["role"]) == "admin":
                active_admins = conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
                ).fetchone()[0]
                if active_admins <= 1:
                    raise UserError("Não é possível desativar o último administrador ativo.")

            new_active = 0 if currently_active else 1
            conn.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (new_active, user_id),
            )
            conn.commit()
            return UserRecord(
                id=int(row["id"]),
                username=target_username,
                role=str(row["role"]),
                is_active=bool(new_active),
                created_at=str(row["created_at"]),
                created_by=str(row["created_by"]),
                last_login_at=str(row["last_login_at"]) if row["last_login_at"] else None,
            )

    def reset_password(self, user_id: int, new_password: str) -> UserRecord:
        self.init_db()
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise UserError(f"A nova senha deve ter pelo menos {MIN_PASSWORD_LENGTH} caracteres.")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, role, is_active, created_at, created_by, last_login_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                raise UserError("Usuário não encontrado.")
            pw_hash = hash_password(new_password)
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (pw_hash, user_id),
            )
            conn.commit()
            return self._row_to_record(row)
