"""Short-lived, network-scoped resolver and TCP samples."""

import json
import os
import socket
import sqlite3
import threading
import time
from pathlib import Path


def network():
    addresses = []
    for family, target in [
        (socket.AF_INET, "192.0.2.1"),
        (socket.AF_INET6, "2001:db8::1"),
    ]:
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as sock:
                sock.connect((target, 53))
                addresses.append(sock.getsockname()[0])
        except OSError:
            pass
    return addresses


class Cache:
    def __init__(self, refresh=False, path=None):
        if path is None:
            root = Path(
                os.getenv("LOCALAPPDATA")
                or os.getenv("XDG_CACHE_HOME")
                or Path.home() / ".cache"
            )
            path = root / "dns-query" / "cache.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.network = network()
        self.refresh = refresh
        self.lock = threading.Lock()
        self.hits = 0
        self.pending = {}
        self.db = sqlite3.connect(path, check_same_thread=False)
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS samples (key TEXT PRIMARY KEY, value TEXT, expires REAL)"
            )
            self.db.execute("DELETE FROM samples WHERE expires<=?", (time.time(),))

    def get(self, key):
        if self.refresh:
            return None
        with self.lock:
            encoded = json.dumps([self.network, key])
            if encoded in self.pending:
                value, expiry = self.pending[encoded]
                if expiry > time.time():
                    self.hits += 1
                    return value
            row = self.db.execute(
                "SELECT value FROM samples WHERE key=? AND expires>?",
                (encoded, time.time()),
            ).fetchone()
            if row:
                self.hits += 1
                return json.loads(row[0])

    def put(self, key, value, ttl):
        if ttl > 0:
            with self.lock:
                self.pending[json.dumps([self.network, key])] = (
                    value,
                    time.time() + ttl,
                )

    def close(self):
        try:
            self.db.executemany(
                "INSERT OR REPLACE INTO samples VALUES (?,?,?)",
                [
                    (key, json.dumps(value), expiry)
                    for key, (value, expiry) in self.pending.items()
                ],
            )
            self.db.commit()
        finally:
            self.db.close()


def manage(action):
    cache = Cache()
    try:
        if action == "clear":
            cache.db.execute("DELETE FROM samples")
        print(
            "cached records:",
            cache.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0],
        )
    finally:
        cache.close()
