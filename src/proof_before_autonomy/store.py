"""Persistence: SQLAlchemy tables, transactions and a tamper-evident audit log.

Documents are stored as validated JSON next to the few columns that are queried.
SQLite is the default (ADR-0008); nothing here uses SQLite-only SQL except the
foreign-key pragma, which is applied only when SQLite is in use.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Connection,
    Engine,
    ForeignKeyConstraint,
    UniqueConstraint,
    create_engine,
    event,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

from proof_before_autonomy.config import canonical_hash

GENESIS_HASH = "0" * 64


def now() -> str:
    """Current time as ISO-8601 UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    pass


class CaseRow(Base):
    """One version of a case. An amendment adds a version; it never edits one."""

    __tablename__ = "cases"

    case_id: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    state: Mapped[str]
    submission: Mapped[dict[str, Any]] = mapped_column(JSON)
    submission_hash: Mapped[str] = mapped_column(index=True)
    outcome: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    label: Mapped[str]
    created_by: Mapped[str]
    created_at: Mapped[str]
    due_at: Mapped[str]


class DecisionRow(Base):
    __tablename__ = "decisions"
    __table_args__ = (
        ForeignKeyConstraint(["case_id", "version"], ["cases.case_id", "cases.version"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[str]
    version: Mapped[int]
    actor_id: Mapped[str]
    role: Mapped[str]
    decision: Mapped[str]
    reason: Mapped[str]
    criterion_ids: Mapped[list[str]] = mapped_column(JSON)
    #: What the system had proposed, so an override is always visible.
    recommendation: Mapped[str]
    override_code: Mapped[str | None]
    decided_at: Mapped[str]


class CommunicationRow(Base):
    __tablename__ = "communications"
    __table_args__ = (
        ForeignKeyConstraint(["case_id", "version"], ["cases.case_id", "cases.version"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[str]
    version: Mapped[int]
    audience: Mapped[str]
    body: Mapped[str]
    status: Mapped[str]
    approved_by: Mapped[str | None]
    approved_at: Mapped[str | None]


class ApprovalRow(Base):
    """One person's approval. The constraint stops anyone from approving twice."""

    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("subject", "actor_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subject: Mapped[str] = mapped_column(index=True)
    actor_id: Mapped[str]
    reason: Mapped[str]
    approved_at: Mapped[str]


class EvaluationRow(Base):
    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(unique=True)
    candidate_id: Mapped[str] = mapped_column(index=True)
    #: The release it was compared with. A pass counts only while that one is active.
    champion_id: Mapped[str]
    decision: Mapped[str]
    thresholds_hash: Mapped[str]
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[str]


class ControlRow(Base):
    """Small named switches: emergency stop, active release, published policies."""

    __tablename__ = "controls"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class HumanLabelRow(Base):
    """Labels entered by a person. Edits append; the highest version is current."""

    __tablename__ = "human_labels"
    __table_args__ = (
        CheckConstraint("label IN ('PASS','FAIL','UNSURE')"),
        CheckConstraint("confidence IN ('low','high')"),
    )

    item_id: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str]
    failure_code: Mapped[str | None]
    confidence: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    labeler: Mapped[str]
    labeled_at: Mapped[str]


class AuditRow(Base):
    """Append-only event. Each row includes the hash of the one before it."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    at: Mapped[str]
    actor_id: Mapped[str]
    role: Mapped[str]
    action: Mapped[str]
    subject: Mapped[str]
    result: Mapped[str]
    reason: Mapped[str]
    #: Fingerprint of the case, outcome or decision that this event is about.
    record_hash: Mapped[str]
    #: Unique, so two writers cannot extend the same event and fork the chain.
    previous_hash: Mapped[str] = mapped_column(unique=True)
    hash: Mapped[str]

    def content(self) -> dict[str, str]:
        return {
            "at": self.at, "actor_id": self.actor_id, "role": self.role, "action": self.action,
            "subject": self.subject, "result": self.result, "reason": self.reason,
            "record_hash": self.record_hash, "previous_hash": self.previous_hash,
        }  # fmt: skip


def submission_fingerprint(row: CaseRow) -> str:
    return canonical_hash(["submission", row.case_id, row.version, row.submission])


def outcome_fingerprint(row: CaseRow) -> str:
    return canonical_hash(["outcome", row.case_id, row.version, row.outcome])


def decision_fingerprint(row: DecisionRow) -> str:
    columns = [c.name for c in row.__table__.columns if c.name != "id"]
    return canonical_hash(["decision", {name: getattr(row, name) for name in columns}])


class Store:
    """Owns the engine and hands out short transactions."""

    def __init__(self, url: str) -> None:
        in_memory = url in {"sqlite://", "sqlite:///:memory:"}
        options: dict[str, Any] = {}
        if url.startswith("sqlite"):
            options["connect_args"] = {"check_same_thread": False}
        if in_memory:
            options["poolclass"] = StaticPool
        # Error messages would otherwise include the values, which are document text.
        self.engine: Engine = create_engine(url, hide_parameters=True, **options)
        self._writer = self.engine.execution_options(pba_write=True)
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", self._on_connect)
            event.listen(self.engine, "begin", self._on_begin)
        # Serializes writers in this process, so the audit chain has one order.
        self._write_lock = threading.Lock()
        # An in-memory database is one shared connection, so readers must wait too.
        self._read_lock: AbstractContextManager[Any] = (
            self._write_lock if in_memory else nullcontext()
        )
        Base.metadata.create_all(self.engine)

    @staticmethod
    def _on_connect(connection: Any, _record: Any) -> None:
        connection.isolation_level = None  # Transactions are started below instead.
        connection.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _on_begin(connection: Connection) -> None:
        """Take SQLite's write lock before reading, so a write never acts on old state.

        This also covers a second process, such as the MCP server beside the web server.
        """
        writing = connection.get_execution_options().get("pba_write", False)
        connection.exec_driver_sql("BEGIN IMMEDIATE" if writing else "BEGIN")

    @contextmanager
    def read(self) -> Iterator[Session]:
        """Short read. Do not open another transaction inside it."""
        with self._read_lock, Session(self.engine, expire_on_commit=False) as session:
            yield session

    @contextmanager
    def write(self) -> Iterator[Session]:
        """All-or-nothing transaction. The change and its audit event commit together."""
        with (
            self._write_lock,
            Session(self._writer, expire_on_commit=False) as session,
            session.begin(),
        ):
            yield session

    @staticmethod
    def audit(
        session: Session, *, actor_id: str, role: str, action: str, subject: str,
        result: str = "ok", reason: str = "", record_hash: str = "",
    ) -> None:  # fmt: skip
        last = session.scalar(select(AuditRow).order_by(AuditRow.id.desc()).limit(1))
        row = AuditRow(
            at=now(), actor_id=actor_id, role=role, action=action, subject=subject,
            result=result, reason=reason, record_hash=record_hash,
            previous_hash=last.hash if last else GENESIS_HASH,
        )  # fmt: skip
        row.hash = canonical_hash(row.content())
        session.add(row)
        session.flush()

    def audit_chain_is_intact(self) -> bool:
        """Recompute every hash, then match events with the records they describe.

        Editing, removing or reordering an event breaks the chain. Editing, adding or
        removing a submission, outcome or decision leaves a fingerprint without a match.
        """
        with self.read() as session:
            previous, logged = GENESIS_HASH, set()
            for row in session.scalars(select(AuditRow).order_by(AuditRow.id)):
                if row.previous_hash != previous or row.hash != canonical_hash(row.content()):
                    return False
                previous = row.hash
                logged.add(row.record_hash)
            cases = list(session.scalars(select(CaseRow)))
            present = {submission_fingerprint(c) for c in cases}
            present |= {outcome_fingerprint(c) for c in cases if c.outcome is not None}
            present |= {decision_fingerprint(d) for d in session.scalars(select(DecisionRow))}
        return logged - {""} == present

    @staticmethod
    def latest_case(session: Session, case_id: str) -> CaseRow | None:
        return session.scalar(
            select(CaseRow).where(CaseRow.case_id == case_id).order_by(CaseRow.version.desc())
        )

    @staticmethod
    def latest_cases(session: Session) -> list[CaseRow]:
        """Newest version of every case, most recent case first."""
        newest = (
            select(CaseRow.case_id, func.max(CaseRow.version).label("version"))
            .group_by(CaseRow.case_id)
            .subquery()
        )
        joined = select(CaseRow).join(
            newest,
            (CaseRow.case_id == newest.c.case_id) & (CaseRow.version == newest.c.version),
        )
        return list(session.scalars(joined.order_by(CaseRow.case_id.desc())))

    @staticmethod
    def get_control(session: Session, key: str, default: Any = None) -> Any:
        row = session.get(ControlRow, key)
        return default if row is None else row.value

    @staticmethod
    def set_control(session: Session, key: str, value: Any) -> None:
        session.merge(ControlRow(key=key, value=value))
