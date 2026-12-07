
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PostInteractionSummaryResponse(BaseModel):
    """Structured response produced by the Post-Interaction Summary Agent."""

    model_config = ConfigDict(extra="ignore")

    agent_name: str = "PostInteractionSummaryAgent"

    status: Literal["success", "no_data", "error"]

    session_id: str | None = None

    customer_issue: str = "Not recorded"
    customer_concerns: list[str] = Field(default_factory=list)
    agent_actions: list[str] = Field(default_factory=list)
    identified_intents: list[str] = Field(default_factory=list)

    customer_turns: int = Field(default=0, ge=0)
    agent_replies: int = Field(default=0, ge=0)

    sentiment_journey: list[dict[str, Any]] = Field(
        default_factory=list
    )
    frustration_trend: str = "Not available"

    resolution_status: str = "Unverified"
    resolution_evidence: str | None = None

    coaching_strengths: list[str] = Field(default_factory=list)
    coaching_improvements: list[str] = Field(default_factory=list)

    recommendations: list[str] = Field(default_factory=list)

    error: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self) -> PostInteractionSummaryResponse:
        if self.status == "success" and self.error:
            raise ValueError("Successful response cannot contain an error.")

        if self.status == "error" and not self.error:
            raise ValueError("Error response requires an error message.")

        if self.status == "no_data" and self.customer_turns + self.agent_replies > 0:
            raise ValueError("No-data response cannot contain conversation turns.")

        return self

    @classmethod
    def create_success(
        cls,
        session_id: str,
        **kwargs: Any,
    ) -> PostInteractionSummaryResponse:
        return cls(
            status="success",
            session_id=session_id,
            **kwargs,
        )

    @classmethod
    def create_no_data(
        cls,
        session_id: str | None = None,
    ) -> PostInteractionSummaryResponse:
        return cls(
            status="no_data",
            session_id=session_id,
        )

    @classmethod
    def create_error(
        cls,
        error_message: str,
        session_id: str | None = None,
    ) -> PostInteractionSummaryResponse:
        return cls(
            status="error",
            session_id=session_id,
            error=error_message,
        )

    def to_agent_result(
        self,
        session_id: str | None = None,
    ) -> Any:
        """Convert the response into the shared AgentResult contract."""
        from backend.core.data_models import AgentResult

        sid = session_id or self.session_id or "sess-default"

        return AgentResult(
            session_id=sid,
            agent_type=self.agent_name,
            result=self.model_dump(),
        )
