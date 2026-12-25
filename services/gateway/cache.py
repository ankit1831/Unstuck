from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

BLOCKED_CACHE_NAMESPACES = frozenset({"tutor_chat"})


def normalize_cache_key_text(text: str) -> str:
    norm = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in norm.split("\n")]
    return "\n".join(lines)


def make_cache_key(namespace: str, raw_key: str) -> str:
    payload = f"{namespace.strip().lower()}\n---\n{normalize_cache_key_text(raw_key)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class GatewayCache:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._hits = 0
        self._misses = 0
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS gateway_cache (
                    cache_key TEXT PRIMARY KEY,
                    namespace TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    expires_at REAL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_gateway_cache_ns ON gateway_cache(namespace)"
            )
            self._conn.commit()

    def get(self, namespace: str, raw_key: str) -> dict[str, Any] | None:
        ns = namespace.strip().lower()
        key = make_cache_key(ns, raw_key)
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json, expires_at FROM gateway_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                self._misses += 1
                return None
            value_json, expires_at = row
            if expires_at is not None and expires_at <= now:
                self._conn.execute("DELETE FROM gateway_cache WHERE cache_key = ?", (key,))
                self._conn.commit()
                self._misses += 1
                return None
            self._hits += 1
            return json.loads(value_json)

    def set(
        self,
        namespace: str,
        raw_key: str,
        value: dict[str, Any],
        *,
        model_used: str = "",
        ttl_seconds: float | None = None,
    ) -> str:
        ns = namespace.strip().lower()
        if ns in BLOCKED_CACHE_NAMESPACES:
            raise ValueError(f"Caching namespace {ns!r} is disabled because replies are turn-specific.")
        key = make_cache_key(ns, raw_key)
        now = time.time()
        expires_at = (now + ttl_seconds) if ttl_seconds is not None else None
        payload = json.dumps(value, separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO gateway_cache (cache_key, namespace, value_json, model_used, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    model_used = excluded.model_used,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at
                """,
                (key, ns, payload, model_used, now, expires_at),
            )
            self._conn.commit()
        return key

    def delete(self, namespace: str, raw_key: str) -> None:
        key = make_cache_key(namespace.strip().lower(), raw_key)
        with self._lock:
            self._conn.execute("DELETE FROM gateway_cache WHERE cache_key = ?", (key,))
            self._conn.commit()

    def clear(self, namespace: str | None = None) -> None:
        with self._lock:
            if namespace is None:
                self._conn.execute("DELETE FROM gateway_cache")
            else:
                self._conn.execute(
                    "DELETE FROM gateway_cache WHERE namespace = ?",
                    (namespace.strip().lower(),),
                )
            self._conn.commit()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM gateway_cache").fetchone()[0]
            rows = self._conn.execute(
                "SELECT namespace, COUNT(*) FROM gateway_cache GROUP BY namespace"
            ).fetchall()
            hits = self._hits
            misses = self._misses
        lookups = hits + misses
        return {
            "path": str(self.path),
            "entries": int(total),
            "namespaces": {str(ns): int(cnt) for ns, cnt in rows},
            "hits": hits,
            "misses": misses,
            "hit_rate": round(hits / lookups, 4) if lookups else 0.0,
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()