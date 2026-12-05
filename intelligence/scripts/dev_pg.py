"""Provision a disposable local PostgreSQL + test identity fixtures.

This exists so the engine, the API and the browser UI can be exercised against a
real PostgreSQL server without touching the production database, and without any
authentication bypass: the fixtures are ordinary ``users`` / ``user_roles`` rows
in a throw-away cluster, and sign-in goes through the application's normal
``/login`` endpoint with real password hashes.

    export INTELLIGENCE_DEV_PG_PASSWORD='<local-only value>'
    python -m intelligence.scripts.dev_pg start
    python -m intelligence.scripts.dev_pg status
    python -m intelligence.scripts.dev_pg stop
    python -m intelligence.scripts.dev_pg reset

Nothing here is imported by the application at runtime.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_PORT = 55432
DEFAULT_DB = "eoc_local"
# The disposable fixture users' password is never stored in source: it is read
# from this environment variable and the seed step fails loudly when it is unset.
PASSWORD_ENV = "INTELLIGENCE_DEV_PG_PASSWORD"

IDENTITY_DDL = """
CREATE TABLE IF NOT EXISTS roles (
    role_id SERIAL PRIMARY KEY,
    role_name TEXT NOT NULL UNIQUE,
    description TEXT
);
CREATE TABLE IF NOT EXISTS permissions (
    permission_id SERIAL PRIMARY KEY,
    permission_code TEXT NOT NULL UNIQUE,
    description TEXT
);
CREATE TABLE IF NOT EXISTS role_permissions (
    role_id INTEGER NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    permission_code TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (role_id, permission_code)
);
-- The application joins role_permissions to permissions by permission_id.
ALTER TABLE role_permissions ADD COLUMN IF NOT EXISTS permission_id INTEGER;
CREATE TABLE IF NOT EXISTS role_inheritance (
    child_role_id INTEGER NOT NULL,
    parent_role_id INTEGER NOT NULL,
    PRIMARY KEY (child_role_id, parent_role_id)
);
CREATE TABLE IF NOT EXISTS user_roles (
    user_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, role_id)
);
CREATE TABLE IF NOT EXISTS user_branches (
    user_id INTEGER NOT NULL,
    branch_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, branch_id)
);
CREATE TABLE IF NOT EXISTS auth_control (
    id INTEGER PRIMARY KEY,
    token_generation INTEGER NOT NULL DEFAULT 0
);
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS role_id INTEGER;
ALTER TABLE branches ADD COLUMN IF NOT EXISTS has_geographic_scope BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE branches ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE branches ADD COLUMN IF NOT EXISTS branch_code TEXT;
INSERT INTO auth_control (id, token_generation) VALUES (1, 0) ON CONFLICT (id) DO NOTHING;
"""

# The EOC identity/permission vocabulary is owned by the host application; these
# codes only exist so the disposable instance has non-empty permission sets.
SEEDED_PERMISSIONS = (
    "missions.view",
    "missions.edit",
    "volunteers.view",
    "branches.view",
    "users.view",
    "users.manage",
    "reports.view",
)

USERS = (
    ("owner", "مالك تجريبي", "OWNER"),
    ("manager", "مدير تجريبي", "MANAGER"),
    ("supervisor", "مشرف تجريبي", "SUPERVISOR"),
)


def pg_bin_dir() -> Path:
    explicit = os.getenv("INTELLIGENCE_PG_BIN", "").strip()
    candidates = [explicit] if explicit else []
    candidates += [
        r"C:\Program Files\PostgreSQL\18\bin",
        r"C:\Program Files\PostgreSQL\17\bin",
        r"C:\Program Files\PostgreSQL\16\bin",
        "/usr/lib/postgresql/18/bin",
        "/usr/lib/postgresql/17/bin",
        "/usr/local/bin",
    ]
    for candidate in candidates:
        if candidate and (Path(candidate) / ("initdb.exe" if os.name == "nt" else "initdb")).exists():
            return Path(candidate)
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    raise SystemExit(
        "PostgreSQL server binaries were not found. Set INTELLIGENCE_PG_BIN to the bin directory."
    )


def data_dir() -> Path:
    explicit = os.getenv("INTELLIGENCE_DEV_PG_DIR", "").strip()
    if explicit:
        return Path(explicit)
    return Path(tempfile.gettempdir()) / "eoc_intel_pg"


def dev_password() -> str:
    """Fixture password from the environment; never a literal in this file."""
    value = os.getenv(PASSWORD_ENV, "").strip()
    if not value:
        raise SystemExit(
            f"{PASSWORD_ENV} is not set. Export a local-only password before seeding the "
            "disposable test users, for example:\n"
            f"  export {PASSWORD_ENV}='<local-test-password>'"
        )
    return value


def _tool(bin_dir: Path, name: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    return str(bin_dir / f"{name}{suffix}")


def _listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def dsn(db: str = DEFAULT_DB, port: int = DEFAULT_PORT) -> str:
    return f"postgresql://postgres@127.0.0.1:{port}/{db}"


def start(port: int = DEFAULT_PORT, db: str = DEFAULT_DB) -> str:
    bin_dir = pg_bin_dir()
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    data = root / "data"
    log_path = root / "server.log"

    if not (data / "PG_VERSION").exists():
        log = open(root / "initdb.log", "w", encoding="utf-8")
        try:
            subprocess.run(
                [_tool(bin_dir, "initdb"), "-D", str(data), "-U", "postgres", "-A", "trust",
                 "-E", "UTF8", "--locale=C"],
                stdout=log, stderr=subprocess.STDOUT, check=True, timeout=300,
            )
        finally:
            log.close()

    if not _listening(port):
        # pg_ctl opens ``log_path`` itself for the server process. On Windows,
        # keeping that same file open as pg_ctl's stdout prevents the server
        # from acquiring it and startup fails with a sharing violation.
        ctl_log = open(root / "pg_ctl.log", "a", encoding="utf-8")
        try:
            # Keep control output separate from PostgreSQL's server log.
            subprocess.run(
                [_tool(bin_dir, "pg_ctl"), "-D", str(data), "-l", str(log_path),
                 "-o", f"-p {port} -h 127.0.0.1", "-w", "start"],
                stdout=ctl_log, stderr=subprocess.STDOUT, check=True, timeout=120,
            )
        finally:
            ctl_log.close()

    import psycopg

    admin = psycopg.connect(dsn("postgres", port), connect_timeout=10, autocommit=True)
    try:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [db]).fetchone()
        if not exists:
            admin.execute(f'CREATE DATABASE "{db}"')
    finally:
        admin.close()

    connection = psycopg.connect(dsn(db, port), connect_timeout=10, autocommit=True)
    try:
        schema_path = REPO_ROOT / "tests" / "n1_test_schema.sql"
        if schema_path.exists():
            connection.execute(schema_path.read_text(encoding="utf-8"))
        connection.execute(IDENTITY_DDL)
        _seed(connection)
    finally:
        connection.close()

    return dsn(db, port)


def _seed(connection) -> None:
    from pwdlib import PasswordHash

    hasher = PasswordHash.recommended()
    password_hash = hasher.hash(dev_password())

    for code in SEEDED_PERMISSIONS:
        connection.execute(
            "INSERT INTO permissions (permission_code, description) VALUES (%s, %s) "
            "ON CONFLICT (permission_code) DO NOTHING",
            [code, "disposable local test fixture"],
        )
    # Backfill permission_id for rows created by an earlier version of this file.
    connection.execute(
        "UPDATE role_permissions rp SET permission_id = p.permission_id "
        "FROM permissions p WHERE rp.permission_id IS NULL AND p.permission_code = rp.permission_code"
    )

    role_ids: dict[str, int] = {}
    for role_name in ("OWNER", "MANAGER", "SUPERVISOR"):
        row = connection.execute(
            "INSERT INTO roles (role_name, description) VALUES (%s, %s) "
            "ON CONFLICT (role_name) DO UPDATE SET description = EXCLUDED.description "
            "RETURNING role_id",
            [role_name, "disposable local test role"],
        ).fetchone()
        role_ids[role_name] = int(row[0])

    permission_ids = {
        row[0]: int(row[1])
        for row in connection.execute(
            "SELECT permission_code, permission_id FROM permissions"
        ).fetchall()
    }
    for role_name, role_id in role_ids.items():
        for code in SEEDED_PERMISSIONS:
            connection.execute(
                "INSERT INTO role_permissions (role_id, permission_code, permission_id) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                [role_id, code, permission_ids.get(code)],
            )

    branch_id = connection.execute(
        "INSERT INTO branches (branch_name, branch_code, governorate, has_geographic_scope, is_active) "
        "VALUES (%s, %s, %s, TRUE, TRUE) "
        "ON CONFLICT (branch_id) DO NOTHING RETURNING branch_id",
        ["فرع اختبار محلي", "TEST", "القاهرة"],
    ).fetchone()
    if branch_id is None:
        branch_id = connection.execute(
            "SELECT branch_id FROM branches ORDER BY branch_id LIMIT 1"
        ).fetchone()
    branch_id = int(branch_id[0])

    for username, full_name, role_name in USERS:
        row = connection.execute(
            "INSERT INTO users (full_name, username, password_hash, role, role_id, is_active) "
            "VALUES (%s, %s, %s, %s, %s, TRUE) "
            "ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash, "
            "role = EXCLUDED.role, role_id = EXCLUDED.role_id, is_active = TRUE "
            "RETURNING user_id",
            [full_name, username, password_hash, role_name, role_ids[role_name]],
        ).fetchone()
        user_id = int(row[0])
        connection.execute(
            "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            [user_id, role_ids[role_name]],
        )
        connection.execute(
            "INSERT INTO user_branches (user_id, branch_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            [user_id, branch_id],
        )


def stop() -> None:
    bin_dir = pg_bin_dir()
    data = data_dir() / "data"
    if not (data / "PG_VERSION").exists():
        print("no disposable cluster to stop")
        return
    log = open(data_dir() / "server.log", "a", encoding="utf-8")
    try:
        subprocess.run(
            [_tool(bin_dir, "pg_ctl"), "-D", str(data), "-m", "fast", "-w", "stop"],
            stdout=log, stderr=subprocess.STDOUT, timeout=120, check=False,
        )
    finally:
        log.close()
    print("stopped")


def status(port: int = DEFAULT_PORT) -> int:
    print(f"cluster data: {data_dir() / 'data'}")
    print(f"listening on 127.0.0.1:{port}: {_listening(port)}")
    if not _listening(port):
        return 1
    import psycopg

    connection = psycopg.connect(dsn(DEFAULT_DB, port), connect_timeout=5)
    try:
        version = connection.execute("SELECT version()").fetchone()[0]
        users = connection.execute(
            "SELECT u.username, r.role_name FROM users u "
            "JOIN user_roles ur ON ur.user_id = u.user_id "
            "JOIN roles r ON r.role_id = ur.role_id ORDER BY u.user_id"
        ).fetchall()
        print(version.split(" on ")[0])
        for username, role_name in users:
            print(f"  {username}: {role_name}")
    finally:
        connection.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Disposable local PostgreSQL for EOC verification")
    parser.add_argument("command", choices=("start", "stop", "status", "reset"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--db", default=DEFAULT_DB)
    args = parser.parse_args(argv)

    if args.command == "start":
        print(start(args.port, args.db))
        print("users: owner / manager / supervisor   password: see " + PASSWORD_ENV)
    elif args.command == "stop":
        stop()
    elif args.command == "status":
        return status(args.port)
    elif args.command == "reset":
        stop()
        shutil.rmtree(data_dir(), ignore_errors=True)
        print(start(args.port, args.db))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
