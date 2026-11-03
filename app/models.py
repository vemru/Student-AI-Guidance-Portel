from typing import Any, Optional
from pydantic import BaseModel, Field


class Profile(BaseModel):
    country: Optional[str] = None; level: Optional[str] = None; field: Optional[str] = None
    marks: Optional[str] = None; budget: Optional[str] = None; goal: Optional[str] = None
    language: Optional[str] = None


class ChatMessage(BaseModel):
    role: str
    content: str

    def model_post_init(self, __context: Any) -> None:
        if self.role == "user" and len(self.content) > 2000:
            raise ValueError("User message exceeds 2000 characters")


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., max_length=20)
    profile: Optional[Profile] = None


class Source(BaseModel):
    id: str
    title: str
    url: str
    snippet: str = ""
    date: Optional[str] = None
    label: str = "OFFICIAL"


class Chunk(BaseModel):
    id: str; source_url: str; title: str; text: str
    source_type: str = "official"; country: str = "global"; topic: str = "general"
    level: str = "any"; fetched_at: int; embed_model: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    profile_update: dict[str, Any] = {}
