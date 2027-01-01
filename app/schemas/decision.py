import re
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.chunk import SourceCitation

DecisionRelation = Literal[
    "initial_choice",
    "confirms",
    "revises",
    "supersedes",
    "unfinished_plan",
    "proposal",
]

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class LLMDecisionMilestone(BaseModel):
    """Strict schema validated against raw LLM JSON output."""

    model_config = ConfigDict(extra="forbid")

    event_date: Optional[str] = None
    decision: str = Field(..., min_length=1)
    chosen_option: Optional[str] = None
    rationale: Optional[str] = None
    status_or_relation: DecisionRelation
    citation_ids: List[str] = Field(default_factory=list)

    @field_validator("event_date")
    @classmethod
    def validate_iso_date(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or cleaned.lower() == "null":
            return None
        if not _ISO_DATE_RE.match(cleaned):
            raise ValueError(f"event_date must be YYYY-MM-DD or null, got '{value}'")
        return cleaned


class LLMDecisionTimelineOutput(BaseModel):
    """Top-level JSON schema enforced for timeline synthesis responses."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1)
    timeline: List[LLMDecisionMilestone] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)


class DecisionRecord(BaseModel):
    id: str
    project: Optional[str] = None
    entity: Optional[str] = None
    decision_text: str
    chosen_option: Optional[str] = None
    alternatives: List[str] = Field(default_factory=list)
    rationale: Optional[str] = None
    event_date: Optional[str] = None
    confidence: float = 1.0
    source_chunk_id: str
    source_path: str = ""


class DecisionTimelineItem(BaseModel):
    event_date: Optional[str] = None
    decision: str
    chosen_option: Optional[str] = None
    rationale: Optional[str] = None
    status_or_relation: str = "initial_choice"
    citations: List[SourceCitation] = Field(default_factory=list)


class DecisionTimelineResponse(BaseModel):
    topic: str
    summary: str
    timeline: List[DecisionTimelineItem] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)
