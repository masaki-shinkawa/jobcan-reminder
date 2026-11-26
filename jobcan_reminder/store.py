import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY, platform TEXT NOT NULL,
                    fcm_token TEXT, updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    device_id TEXT NOT NULL, event_id TEXT NOT NULL,
                    channel TEXT NOT NULL, created_at REAL NOT NULL,
                    PRIMARY KEY (device_id, event_id, channel)
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                yield db
        finally:
            db.close()

    def register(self, device_id, platform, token, now):
        with self.connect() as db:
            db.execute("""INSERT INTO devices VALUES (?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET platform=excluded.platform,
                fcm_token=excluded.fcm_token, updated_at=excluded.updated_at""",
                (device_id, platform, token, now.timestamp()))

    def delete(self, device_id):
        with self.connect() as db:
            db.execute("DELETE FROM devices WHERE id=?", (device_id,))

    def registered(self, device_id):
        with self.connect() as db:
            return db.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone() is not None

    def android_devices(self):
        with self.connect() as db:
            return db.execute("SELECT id,fcm_token FROM devices WHERE platform='android' AND fcm_token IS NOT NULL").fetchall()

    def claim(self, device_id, event_id, channel, now):
        with self.connect() as db:
            result = db.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?,?,?)",
                (device_id, event_id, channel, now.timestamp()))
            # Bound delivery history; event IDs include date, so no old delivery is replayed.
            db.execute("DELETE FROM deliveries WHERE created_at < ?", (now.timestamp() - 31 * 86400,))
            return result.rowcount == 1
