"""Request bodies (responses are plain dicts from serializers.py)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class LoginIn(BaseModel):
    username: str
    password: str


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=6)
    role: Literal["admin", "developer", "reviewer"] = "developer"


class ApplicationIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    endpoint_url: str
    adapter_type: Literal["http_json"] = "http_json"
    environment: str = "staging"
    auth_secret_ref: Optional[str] = Field(default=None, description="Name of an env var holding the bearer token")
    timeout_s: float = Field(default=30.0, gt=0, le=300)
    redaction_allow_list: list[str] = Field(default_factory=list)

    @field_validator("endpoint_url")
    @classmethod
    def _http(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("endpoint_url must start with http:// or https://")
        return v

    @field_validator("auth_secret_ref")
    @classmethod
    def _ref_not_secret(cls, v: Optional[str]) -> Optional[str]:
        if v and not v.replace("_", "").isalnum():
            raise ValueError("auth_secret_ref is the NAME of an environment variable (e.g. SUPPORT_BOT_TOKEN), "
                             "not the secret itself")
        return v or None


class ApplicationPatch(BaseModel):
    description: Optional[str] = None
    endpoint_url: Optional[str] = None
    environment: Optional[str] = None
    auth_secret_ref: Optional[str] = None
    timeout_s: Optional[float] = None
    redaction_allow_list: Optional[list[str]] = None


class VersionIn(BaseModel):
    version_label: str = Field(min_length=1, max_length=80)
    code_commit: Optional[str] = None
    prompt_ref: Optional[str] = None
    model_ref: Optional[str] = None
    retrieval_ref: Optional[str] = None
    tool_schema_ref: Optional[str] = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    notes: str = ""


class DatasetIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    cases: list[dict[str, Any]]
    notes: str = ""


class DatasetVersionIn(BaseModel):
    cases: list[dict[str, Any]]
    notes: str = ""


class DatasetImportIn(BaseModel):
    format: Literal["json", "csv"]
    content: str
    name: Optional[str] = None  # for a new dataset
    dataset_id: Optional[int] = None  # to add a version to an existing dataset
    description: str = ""
    notes: str = ""


class PolicyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    doc: dict[str, Any]


class RunIn(BaseModel):
    app_version_id: int
    dataset_version_id: int
    repeats: int = Field(default=1, ge=1, le=10)
    concurrency: int = Field(default=4, ge=1, le=32)
    judge_enabled: bool = False
    case_keys: Optional[list[str]] = None
    notes: str = ""


class ReleaseIn(BaseModel):
    candidate_run_id: int
    policy_id: int
    baseline_run_id: Optional[int] = None
    use_app_baseline: bool = True


class ReviewIn(BaseModel):
    action: Literal["comment", "approve", "reject", "override"]
    comment: str = ""


class BaselineIn(BaseModel):
    run_id: int


class CiRunIn(BaseModel):
    application: str
    version_label: str
    code_commit: Optional[str] = None
    prompt_ref: Optional[str] = None
    model_ref: Optional[str] = None
    retrieval_ref: Optional[str] = None
    tool_schema_ref: Optional[str] = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    dataset: str
    dataset_version: Optional[int] = None
    repeats: int = Field(default=1, ge=1, le=10)
    judge_enabled: bool = False


class CiGateIn(BaseModel):
    run_id: int
    policy: str = "default"
    baseline_run_id: Optional[int] = None
