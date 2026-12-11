"""SQLAlchemy models.

Changes from the proposal's entity list (section 9), made so that the
reproducibility and governance claims hold:
  * DatasetVersion is a separate, immutable table. Editing a dataset creates a
    new version; runs pin a dataset version, so old runs can always be replayed.
  * Policy rows are versioned (name + version) and never edited in place.
  * ReleaseBundle pins candidate run, baseline run, policy version and the
    SHA-256 of the evidence snapshot; ReviewAction records the sign-off trail.
  * Run stores the evaluator-suite version and judge model; Evaluation stores
    evaluator version and judge prompt version.
  * Result has an ``attempt`` index so repeated runs (stability) are possible.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="developer")  # admin | developer | reviewer
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    endpoint_url: Mapped[str] = mapped_column(String(500))
    adapter_type: Mapped[str] = mapped_column(String(40), default="http_json")
    environment: Mapped[str] = mapped_column(String(40), default="staging")
    auth_secret_ref: Mapped[Optional[str]] = mapped_column(String(120))  # name of env var, never the secret
    timeout_s: Mapped[float] = mapped_column(Float, default=30.0)
    redaction_allow_list: Mapped[list] = mapped_column(JSON, default=list)
    baseline_run_id: Mapped[Optional[int]] = mapped_column(Integer)  # last approved run (no FK: avoids a cycle)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    owner: Mapped[Optional[User]] = relationship()
    versions: Mapped[list["AppVersion"]] = relationship(back_populates="application", order_by="AppVersion.id")


class AppVersion(Base):
    __tablename__ = "app_versions"
    __table_args__ = (UniqueConstraint("application_id", "version_label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    version_label: Mapped[str] = mapped_column(String(80))
    code_commit: Mapped[Optional[str]] = mapped_column(String(80))
    prompt_ref: Mapped[Optional[str]] = mapped_column(String(200))
    model_ref: Mapped[Optional[str]] = mapped_column(String(200))
    retrieval_ref: Mapped[Optional[str]] = mapped_column(String(200))
    tool_schema_ref: Mapped[Optional[str]] = mapped_column(String(200))
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    config_hash: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    application: Mapped[Application] = relationship(back_populates="versions")


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset", order_by="DatasetVersion.version")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64))
    case_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    cases: Mapped[list["Case"]] = relationship(back_populates="dataset_version", order_by="Case.id")


class Case(Base):
    """A test case. Belongs to exactly one immutable dataset version."""
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("dataset_version_id", "case_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_version_id: Mapped[int] = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    case_key: Mapped[str] = mapped_column(String(120))
    input_json: Mapped[dict] = mapped_column(JSON)
    expected_output: Mapped[Optional[str]] = mapped_column(Text)
    context: Mapped[Optional[str]] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    checks: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    dataset_version: Mapped[DatasetVersion] = relationship(back_populates="cases")


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text, default="")
    doc: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_version_id: Mapped[int] = mapped_column(ForeignKey("app_versions.id"), index=True)
    dataset_version_id: Mapped[int] = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|completed|failed
    repeats: Mapped[int] = mapped_column(Integer, default=1)
    concurrency: Mapped[int] = mapped_column(Integer, default=4)
    case_keys: Mapped[Optional[list]] = mapped_column(JSON)  # subset / replay of selected cases
    judge_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    judge_model: Mapped[Optional[str]] = mapped_column(String(120))
    evaluator_suite_version: Mapped[Optional[str]] = mapped_column(String(40))
    environment: Mapped[Optional[str]] = mapped_column(String(40))
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[Optional[dict]] = mapped_column(JSON)
    error: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    app_version: Mapped[AppVersion] = relationship()
    dataset_version: Mapped[DatasetVersion] = relationship()


class Result(Base):
    """One attempt of one case in one run."""
    __tablename__ = "test_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"))
    case_key: Mapped[str] = mapped_column(String(120), index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30))
    passed: Mapped[Optional[bool]] = mapped_column(Boolean)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float)
    http_status: Mapped[Optional[int]] = mapped_column(Integer)
    output_text: Mapped[Optional[str]] = mapped_column(Text)
    raw_response: Mapped[Optional[Any]] = mapped_column(JSON)
    model: Mapped[Optional[str]] = mapped_column(String(200))
    prompt_version: Mapped[Optional[str]] = mapped_column(String(200))
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    trace_id: Mapped[Optional[str]] = mapped_column(String(200))
    events: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[Case] = relationship()
    evaluations: Mapped[list["Evaluation"]] = relationship(back_populates="result", order_by="Evaluation.id")


class Evaluation(Base):
    __tablename__ = "evaluations"
    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("test_results.id"), index=True)
    evaluator: Mapped[str] = mapped_column(String(80))
    evaluator_version: Mapped[str] = mapped_column(String(20))
    family: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(20))
    passed: Mapped[Optional[bool]] = mapped_column(Boolean)
    score: Mapped[Optional[float]] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    judge_model: Mapped[Optional[str]] = mapped_column(String(120))
    judge_prompt_version: Mapped[Optional[str]] = mapped_column(String(40))

    result: Mapped[Result] = relationship(back_populates="evaluations")


class ReleaseBundle(Base):
    """The pinned unit of review: candidate + baseline + policy + evidence hash + decision."""
    __tablename__ = "release_bundles"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    candidate_run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    baseline_run_id: Mapped[Optional[int]] = mapped_column(ForeignKey("runs.id"))
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id"))
    computed_decision: Mapped[str] = mapped_column(String(10))  # PASS | REVIEW | BLOCK (from the policy engine)
    reason_codes: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[dict] = mapped_column(JSON)
    evidence_sha256: Mapped[str] = mapped_column(String(64))
    # AUTO_APPROVED | PENDING_REVIEW | APPROVED | REJECTED | BLOCKED | OVERRIDDEN
    status: Mapped[str] = mapped_column(String(20))
    final_decision: Mapped[str] = mapped_column(String(10))  # what CI should act on
    created_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_by: Mapped[Optional[str]] = mapped_column(String(80))
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship()
    policy: Mapped[Policy] = relationship()
    actions: Mapped[list["ReviewAction"]] = relationship(back_populates="bundle", order_by="ReviewAction.id")


class ReviewAction(Base):
    __tablename__ = "review_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    bundle_id: Mapped[int] = mapped_column(ForeignKey("release_bundles.id"), index=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(20))  # comment | approve | reject | override
    comment: Mapped[str] = mapped_column(Text, default="")
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[Optional[str]] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    bundle: Mapped[ReleaseBundle] = relationship(back_populates="actions")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
