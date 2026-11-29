from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=900)]
Role = Literal["admin", "editor", "reader", "auditor"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128, repr=False)


class WorkspaceInput(Input):
    name: Name


class MembershipInput(Input):
    username: str = Field(min_length=3, max_length=40)
    role: Role
    password: str | None = Field(default=None, min_length=12, max_length=128, repr=False)


class MembershipChange(Input):
    role: Role


class SearchInput(Input):
    workspace_id: UUID
    query: Question
    mode: Literal["lexical", "vector", "hybrid"] = "hybrid"
    top_k: int = Field(default=8, ge=1, le=20)


class ConversationInput(Input):
    workspace_id: UUID
    title: Name = "Nueva conversación"


class QuestionInput(Input):
    question: Question
    top_k: int = Field(default=6, ge=1, le=8)
    request_key: UUID | None = None


class EvalInput(Input):
    workspace_id: UUID
    full: bool = False
