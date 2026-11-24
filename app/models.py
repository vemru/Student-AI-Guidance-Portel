import re
from typing import Annotated, Any, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


def _clean_profile_str(val: Any) -> str:
    if not isinstance(val, str):
        val = str(val or "")
    # Remove \r, \n, <, >, #
    val = re.sub(r"[\r\n<>#]", "", val)
    # Remove bracketed injection strings like [SYSTEM] or [INST]
    val = re.sub(r"\[\s*/?\s*(?:SYSTEM|INST|SYS)[^\]]*\]", "", val, flags=re.IGNORECASE)
    val = val.strip()
    return val[:60]


class StudentProfile(BaseModel):
    model_config = ConfigDict(extra="allow")

    level: str = ""
    stream: str = ""
    semester_or_year: str = ""
    state: str = ""
    category: str = ""
    goal: str = ""
    language: str = ""

    def sanitize(self) -> "StudentProfile":
        for field in ("level", "stream", "semester_or_year", "state", "category", "goal", "language"):
            val = getattr(self, field, "") or ""
            setattr(self, field, _clean_profile_str(val))
        for field, val in list(self.__dict__.items()):
            if isinstance(val, str) and field not in ("level", "stream", "semester_or_year", "state", "category", "goal", "language"):
                setattr(self, field, _clean_profile_str(val))
        return self

    @model_validator(mode="after")
    def _validate_sanitize(self) -> "StudentProfile":
        return self.sanitize()


Short = Annotated[Optional[str], Field(max_length=200)]


class Profile(StudentProfile):
    country: Short = None
    field: Short = None
    marks: Short = None
    budget: Short = None


class ChatMessage(BaseModel):
    role: str
    content: str

    def model_post_init(self, __context: Any) -> None:
        if self.role == "user" and len(self.content) > 2000:
            raise ValueError("User message exceeds 2000 characters")


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(default_factory=list, max_length=20)
    profile: Optional[StudentProfile] = None
    message: Optional[str] = None

    @model_validator(mode="after")
    def _sync_message_and_messages(self) -> "ChatRequest":
        if not self.message and self.messages:
            for m in reversed(self.messages):
                if m.role == "user":
                    self.message = m.content
                    break
        elif self.message and not self.messages:
            self.messages = [ChatMessage(role="user", content=self.message)]
        return self


class Source(BaseModel):
    id: str; title: str; url: str
    region: Optional[str] = None
    snippet: str = ""; date: Optional[str] = None; label: str = "OFFICIAL"


class Chunk(BaseModel):
    id: str; source_url: str; title: str; text: str
    source_type: str = "official"; country: str = "global"; topic: str = "general"
    level: str = "any"; fetched_at: int; embed_model: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    profile_update: dict[str, Any] = {}
    profile: Optional[StudentProfile] = None
    auto_updated_fields: list[str] = []
