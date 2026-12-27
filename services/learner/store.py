from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from contextlib import contextmanager
from services.learner.bkt import (
    DEFAULT_BKT,
    BKTParams,
    bkt_update,
    decay_mastery,
    format_learner_context,
    normalize_concept,
    recommend_hint_level,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "experiments" / "learner_state.db"


def resolve_default_db_path() -> Path:
    custom = os.environ.get("UNSTUCK_DB_PATH", "").strip()
    if custom:
        return Path(custom)
    railway_vol = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    if railway_vol:
        return Path(railway_vol) / "learner_state.db"
    return DEFAULT_DB_PATH


@dataclass
class LearnerProfile:
    learner_id: str
    display_name: str
    total_attempts: int
    pass_rate: float
    overall_mastery: float
    concepts: dict[str, dict[str, Any]] = field(default_factory=dict)
    weakest_concepts: list[dict[str, Any]] = field(default_factory=list)
    recurring_traps: list[dict[str, Any]] = field(default_factory=list)
    spaced_review_queue: list[dict[str, Any]] = field(default_factory=list)
    recent_attempts: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "learner_id": self.learner_id,
            "display_name": self.display_name,
            "total_attempts": self.total_attempts,
            "pass_rate": self.pass_rate,
            "overall_mastery": self.overall_mastery,
            "concepts": self.concepts,
            "weakest_concepts": self.weakest_concepts,
            "recurring_traps": self.recurring_traps,
            "spaced_review_queue": self.spaced_review_queue,
            "recent_attempts": self.recent_attempts,
        }


class LearnerStore:
    def __init__(
        self,
        db_path: Path | str | None = None,
        params: BKTParams = DEFAULT_BKT,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else resolve_default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.params = params
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS learners (
                    learner_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    learner_id TEXT NOT NULL,
                    problem TEXT NOT NULL,
                    language TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    verified_bug INTEGER NOT NULL,
                    fault_tags_json TEXT NOT NULL,
                    hint_level_used INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_attempts_learner
                    ON attempts(learner_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS concept_mastery (
                    learner_id TEXT NOT NULL,
                    concept TEXT NOT NULL,
                    p_mastery REAL NOT NULL,
                    attempts_count INTEGER NOT NULL DEFAULT 0,
                    fail_count INTEGER NOT NULL DEFAULT 0,
                    pass_count INTEGER NOT NULL DEFAULT 0,
                    consecutive_fails INTEGER NOT NULL DEFAULT 0,
                    last_seen_at REAL NOT NULL,
                    PRIMARY KEY (learner_id, concept)
                );
                """
            )

    def ensure_learner(
        self,
        learner_id: str,
        display_name: str = "",
        *,
        now: float | None = None,
    ) -> None:
        lid = (learner_id or "anonymous").strip() or "anonymous"
        ts = float(now if now is not None else time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO learners (learner_id, display_name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(learner_id) DO UPDATE SET
                    display_name = CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE learners.display_name END,
                    updated_at = excluded.updated_at
                """,
                (lid, display_name.strip(), ts, ts),
            )

    def record_attempt(
        self,
        learner_id: str,
        *,
        problem: str,
        language: str,
        verdict: str,
        verified_bug: bool,
        fault_tags: list[str] | None = None,
        hint_level_used: int = 1,
        display_name: str = "",
        timestamp: float | None = None,
    ) -> dict[str, Any]:
        lid = (learner_id or "anonymous").strip() or "anonymous"
        ts = float(timestamp if timestamp is not None else time.time())
        passed = not bool(verified_bug) and verdict == "passed"
        raw_tags = [str(t).strip() for t in (fault_tags or []) if str(t).strip()]
        concepts = sorted({normalize_concept(t) for t in raw_tags})
        if not concepts:
            concepts = [normalize_concept(verdict)]

        self.ensure_learner(lid, display_name=display_name, now=ts)
        updated_concepts: dict[str, float] = {}

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO attempts (
                    learner_id, problem, language, verdict, verified_bug,
                    fault_tags_json, hint_level_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lid,
                    problem or "unknown_problem",
                    language or "python",
                    verdict or "unknown",
                    1 if verified_bug else 0,
                    json.dumps(raw_tags),
                    int(hint_level_used),
                    ts,
                ),
            )

            for concept in concepts:
                row = conn.execute(
                    """
                    SELECT p_mastery, attempts_count, fail_count, pass_count, consecutive_fails, last_seen_at
                    FROM concept_mastery
                    WHERE learner_id = ? AND concept = ?
                    """,
                    (lid, concept),
                ).fetchone()

                if row is None:
                    prior = self.params.p_init
                    attempts_c = 0
                    fail_c = 0
                    pass_c = 0
                    consec_f = 0
                else:
                    elapsed_days = max(0.0, (ts - float(row["last_seen_at"])) / 86400.0)
                    prior = decay_mastery(float(row["p_mastery"]), elapsed_days, self.params)
                    attempts_c = int(row["attempts_count"])
                    fail_c = int(row["fail_count"])
                    pass_c = int(row["pass_count"])
                    consec_f = int(row["consecutive_fails"])

                p_next = bkt_update(
                    prior,
                    passed=passed,
                    hint_level_used=hint_level_used,
                    params=self.params,
                )
                attempts_c += 1
                if passed:
                    pass_c += 1
                    consec_f = 0
                else:
                    fail_c += 1
                    consec_f += 1

                conn.execute(
                    """
                    INSERT INTO concept_mastery (
                        learner_id, concept, p_mastery, attempts_count,
                        fail_count, pass_count, consecutive_fails, last_seen_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(learner_id, concept) DO UPDATE SET
                        p_mastery = excluded.p_mastery,
                        attempts_count = excluded.attempts_count,
                        fail_count = excluded.fail_count,
                        pass_count = excluded.pass_count,
                        consecutive_fails = excluded.consecutive_fails,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (lid, concept, p_next, attempts_c, fail_c, pass_c, consec_f, ts),
                )
                updated_concepts[concept] = p_next

        return {
            "learner_id": lid,
            "passed": passed,
            "concepts_updated": updated_concepts,
        }

    def get_profile(
        self,
        learner_id: str,
        *,
        now: float | None = None,
        recent_limit: int = 10,
    ) -> LearnerProfile:
        lid = (learner_id or "anonymous").strip() or "anonymous"
        ts = float(now if now is not None else time.time())

        with self._connect() as conn:
            learner_row = conn.execute(
                "SELECT display_name FROM learners WHERE learner_id = ?",
                (lid,),
            ).fetchone()
            display_name = str(learner_row["display_name"]) if learner_row else ""

            stats_row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN verified_bug = 0 AND verdict = 'passed' THEN 1 ELSE 0 END) AS passed
                FROM attempts
                WHERE learner_id = ?
                """,
                (lid,),
            ).fetchone()
            total_attempts = int(stats_row["total"] or 0)
            passed_attempts = int(stats_row["passed"] or 0)
            pass_rate = round(passed_attempts / total_attempts, 4) if total_attempts else 0.0

            concept_rows = conn.execute(
                """
                SELECT concept, p_mastery, attempts_count, fail_count, pass_count, consecutive_fails, last_seen_at
                FROM concept_mastery
                WHERE learner_id = ?
                ORDER BY concept ASC
                """,
                (lid,),
            ).fetchall()

            attempt_rows = conn.execute(
                """
                SELECT problem, language, verdict, verified_bug, fault_tags_json, hint_level_used, created_at
                FROM attempts
                WHERE learner_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (lid, recent_limit),
            ).fetchall()

        concepts: dict[str, dict[str, Any]] = {}
        concept_list: list[dict[str, Any]] = []
        for r in concept_rows:
            elapsed_days = max(0.0, (ts - float(r["last_seen_at"])) / 86400.0)
            decayed = decay_mastery(float(r["p_mastery"]), elapsed_days, self.params)
            review_priority = round((1.0 - decayed) + min(elapsed_days / 30.0, 0.5) + 0.15 * int(r["consecutive_fails"]), 4)
            entry = {
                "concept": str(r["concept"]),
                "raw_mastery": round(float(r["p_mastery"]), 4),
                "decayed_mastery": decayed,
                "attempts_count": int(r["attempts_count"]),
                "fail_count": int(r["fail_count"]),
                "pass_count": int(r["pass_count"]),
                "consecutive_fails": int(r["consecutive_fails"]),
                "days_since_seen": round(elapsed_days, 2),
                "review_priority": review_priority,
            }
            concepts[entry["concept"]] = entry
            concept_list.append(entry)

        overall_mastery = (
            round(sum(c["decayed_mastery"] for c in concept_list) / len(concept_list), 4)
            if concept_list
            else self.params.p_init
        )
        weakest = sorted(concept_list, key=lambda c: (c["decayed_mastery"], -c["fail_count"]))[:5]
        recurring = sorted(
            [c for c in concept_list if c["consecutive_fails"] >= 2],
            key=lambda c: (-c["consecutive_fails"], c["decayed_mastery"]),
        )
        review_queue = sorted(concept_list, key=lambda c: -c["review_priority"])[:5]

        recent = [
            {
                "problem": str(r["problem"]),
                "language": str(r["language"]),
                "verdict": str(r["verdict"]),
                "verified_bug": bool(r["verified_bug"]),
                "fault_tags": json.loads(r["fault_tags_json"]),
                "hint_level_used": int(r["hint_level_used"]),
                "created_at": float(r["created_at"]),
            }
            for r in attempt_rows
        ]

        return LearnerProfile(
            learner_id=lid,
            display_name=display_name,
            total_attempts=total_attempts,
            pass_rate=pass_rate,
            overall_mastery=overall_mastery,
            concepts=concepts,
            weakest_concepts=weakest,
            recurring_traps=recurring,
            spaced_review_queue=review_queue,
            recent_attempts=recent,
        )

    def get_council_context(
        self,
        learner_id: str,
        *,
        active_fault_tags: list[str] | None = None,
        requested_level: int | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        profile = self.get_profile(learner_id, now=now)
        pdict = profile.to_dict()
        rec_level, reason = recommend_hint_level(
            pdict["concepts"],
            active_fault_tags=active_fault_tags,
            requested_level=requested_level,
        )
        summary = format_learner_context(
            pdict,
            active_fault_tags=active_fault_tags,
            recommended_level=rec_level,
            reason=reason,
        )
        return {
            "learner_id": profile.learner_id,
            "summary_text": summary,
            "recommended_hint_level": rec_level,
            "recommendation_reason": reason,
            "overall_mastery": profile.overall_mastery,
            "recurring_traps": [r["concept"] for r in profile.recurring_traps],
        }
    def get_attempts_history(
        self,
        learner_id: str,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lid = (learner_id or "anonymous").strip() or "anonymous"
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, problem, language, verdict, verified_bug,
                       fault_tags_json, hint_level_used, created_at
                FROM attempts
                WHERE learner_id = ?
                ORDER BY created_at ASC, id ASC
                LIMIT ?
                """,
                (lid, limit),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "problem": str(r["problem"]),
                "language": str(r["language"]),
                "verdict": str(r["verdict"]),
                "verified_bug": bool(r["verified_bug"]),
                "fault_tags": json.loads(r["fault_tags_json"]),
                "hint_level_used": int(r["hint_level_used"]),
                "created_at": float(r["created_at"]),
            }
            for r in rows
        ]

    def get_global_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            learners_count = int(
                conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0] or 0
            )
            att = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN verified_bug = 0 AND verdict = 'passed' THEN 1 ELSE 0 END) AS passed
                FROM attempts
                """
            ).fetchone()
            total = int(att["total"] or 0)
            passed = int(att["passed"] or 0)
            top_concepts = conn.execute(
                """
                SELECT concept, SUM(fail_count) AS total_fails, AVG(p_mastery) AS avg_mastery
                FROM concept_mastery
                GROUP BY concept
                ORDER BY total_fails DESC
                LIMIT 5
                """
            ).fetchall()
        return {
            "total_learners": learners_count,
            "total_attempts": total,
            "global_pass_rate": round(passed / total, 4) if total else 0.0,
            "top_global_struggles": [
                {
                    "concept": str(r["concept"]),
                    "total_fails": int(r["total_fails"] or 0),
                    "avg_mastery": round(float(r["avg_mastery"] or 0.0), 3),
                }
                for r in top_concepts
            ],
        }