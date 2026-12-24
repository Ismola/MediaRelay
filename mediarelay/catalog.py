import hashlib
import os
import random
import shutil
import sqlite3
import stat
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime

from .connectors import CHUNK, remote_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS asset (
    sha256 TEXT PRIMARY KEY, sha1 TEXT NOT NULL, size INTEGER NOT NULL,
    name TEXT NOT NULL, source TEXT NOT NULL, imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seen (
    source TEXT NOT NULL, path TEXT NOT NULL, fingerprint TEXT NOT NULL,
    PRIMARY KEY (source, path)
);
CREATE TABLE IF NOT EXISTS job (
    id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL REFERENCES asset,
    destination TEXT NOT NULL, target TEXT NOT NULL, priority INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'QUEUED', attempts INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL DEFAULT 0, error TEXT, reference TEXT,
    UNIQUE (sha256, destination)
);
CREATE INDEX IF NOT EXISTS job_scheduling ON job(status, next_at, priority);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class StorageFull(Exception):
    pass


def open_source(folder, parts):
    """Traverse beneath the trusted mount without following filesystem links."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(folder, flags)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return os.open(
            parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor
        )
    finally:
        os.close(descriptor)


class Catalog:
    def __init__(self, root):
        self.root = root
        self.media = root / "media"
        self.media.mkdir(mode=0o700, exist_ok=True)
        self.temp = self.media / ".temporary"
        self.temp.mkdir(mode=0o700, exist_ok=True)
        for incomplete in self.temp.iterdir():
            if (
                incomplete.name.startswith("camera-")
                and incomplete.is_dir()
                and not incomplete.is_symlink()
            ):
                shutil.rmtree(incomplete)
            elif incomplete.is_file() and incomplete.name.startswith("import-"):
                incomplete.unlink()
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute("UPDATE job SET status='QUEUED' WHERE status='UPLOADING'")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.root / "edge.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def asset_file(self, checksum):
        return self.media / checksum[:2] / checksum

    def import_file(
        self, folder, path, source, config, device_id, fingerprint_path=None
    ):
        relative = fingerprint_path or path.relative_to(folder).as_posix()
        if path.suffix.lower().lstrip(".") not in config.policy.extensions:
            return False
        try:
            fd = open_source(folder, path.relative_to(folder).parts)
        except OSError:
            return False
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(before.st_mode)
                or not 0 < before.st_size <= config.policy.max_asset_mib << 20
            ):
                return False
            fingerprint = (
                f"{before.st_dev}:{before.st_ino}:{before.st_size}:{before.st_mtime_ns}"
            )
            with self.connect() as db:
                old = db.execute(
                    "SELECT fingerprint FROM seen WHERE source=? AND path=?",
                    (source, relative),
                ).fetchone()
            if old and old[0] == fingerprint:
                return False
            return self._copy(
                stream,
                before,
                path.name,
                source,
                relative,
                fingerprint,
                config,
                device_id,
            )

    def _copy(
        self, stream, before, name, source, relative, fingerprint, config, device_id
    ):
        reserve = config.policy.min_free_mib << 20
        if shutil.disk_usage(self.media).free - before.st_size < reserve:
            raise StorageFull
        sha256 = hashlib.sha256()
        sha1 = hashlib.sha1(usedforsecurity=False)
        fd, scratch = tempfile.mkstemp(prefix="import-", dir=self.temp)
        try:
            size = 0
            with os.fdopen(fd, "wb") as target:
                for chunk in iter(lambda: stream.read(CHUNK), b""):
                    size += len(chunk)
                    if (
                        size > before.st_size
                        or shutil.disk_usage(self.media).free < reserve
                    ):
                        raise StorageFull
                    sha256.update(chunk)
                    sha1.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            if (
                size != before.st_size
                or os.fstat(stream.fileno()).st_mtime_ns != before.st_mtime_ns
            ):
                return False
            asset = {
                "sha256": sha256.hexdigest(),
                "sha1": sha1.hexdigest(),
                "size": size,
                "name": name,
                "source": source,
                "imported_at": datetime.now(UTC).isoformat(),
                "device_id": device_id,
            }
            final = self.asset_file(asset["sha256"])
            final.parent.mkdir(mode=0o700, exist_ok=True)
            os.replace(scratch, final)
            for directory in (final.parent, self.media):
                fd = os.open(directory, os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            with self.connect() as db:
                inserted = db.execute(
                    "INSERT OR IGNORE INTO asset VALUES (:sha256,:sha1,:size,:name,:source,:imported_at)",
                    asset,
                ).rowcount
                self.enqueue_rules(db, asset, config)
                db.execute(
                    "INSERT OR REPLACE INTO seen VALUES (?,?,?)",
                    (source, relative, fingerprint),
                )
            return bool(inserted)
        finally:
            if os.path.exists(scratch):
                os.unlink(scratch)

    def enqueue_rules(self, db, asset, config):
        extension = asset["name"].rsplit(".", 1)[-1].lower()
        for rule in sorted(config.rules, key=lambda rule: -rule.priority):
            if rule.extensions and extension not in rule.extensions:
                continue
            if rule.sources and asset["source"] not in rule.sources:
                continue
            db.execute(
                "INSERT OR IGNORE INTO job(sha256,destination,target,priority) VALUES (?,?,?,?)",
                (
                    asset["sha256"],
                    rule.destination,
                    remote_path(rule.path, asset),
                    rule.priority,
                ),
            )

    def claim(self):
        with self.connect() as db:
            # One transaction and a single SQLite write serialize claims.
            row = db.execute(
                """UPDATE job SET status='UPLOADING',attempts=attempts+1
                WHERE id=(SELECT id FROM job WHERE status IN ('QUEUED','RETRY_SCHEDULED')
                    AND next_at<=? ORDER BY priority DESC,id LIMIT 1) RETURNING *""",
                (time.time(),),
            ).fetchone()
            if row is None:
                return None
            asset = db.execute(
                "SELECT * FROM asset WHERE sha256=?", (row["sha256"],)
            ).fetchone()
            return dict(row), dict(asset)

    def finish(self, job, reference=None, error=None):
        if error is None:
            status = "COMPLETED"
            next_at = 0
        elif error.retryable:
            status = "RETRY_SCHEDULED"
            next_at = time.time() + min(
                1800, 5 * 2 ** min(job["attempts"], 10)
            ) * random.uniform(0.8, 1.2)
        else:
            status = "FAILED"
            next_at = 0
        with self.connect() as db:
            db.execute(
                "UPDATE job SET status=?,reference=?,error=?,next_at=? WHERE id=? AND status='UPLOADING'",
                (status, reference, error.code if error else None, next_at, job["id"]),
            )

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE key=?", (key,)
            ).fetchone()
            return row[0] if row else default

    def set(self, key, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))
