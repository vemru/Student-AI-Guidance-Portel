import re
from urllib.parse import unquote_plus
from typing import Annotated, Any, Literal, Optional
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


Short = Annotated[Optional[str], Field(max_length=200)]


class StudentProfile(BaseModel):
    model_config = ConfigDict(extra="allow")

    level: str = ""
    stream: str = ""
    semester_or_year: str = ""
    state: str = ""
    country: Short = None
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


class Profile(StudentProfile):
    field: Short = None
    marks: Short = None
    budget: Short = None


MessageText = Annotated[str, Field(max_length=2000)]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: MessageText


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(default_factory=list, max_length=20)
    profile: Optional[StudentProfile] = None
    message: Optional[MessageText] = None

    @model_validator(mode="after")
    def _validate_latest_message(self) -> "ChatRequest":
        if not self.messages and self.message is not None:
            self.messages = [ChatMessage(role="user", content=self.message)]
        if self.messages:
            latest = self.messages[-1]
            if latest.role != "user" or not latest.content.strip():
                raise ValueError("The conversation must end with a non-empty user message")
            if self.message is not None and self.message != latest.content:
                raise ValueError("The message field must match the final user message")
        return self


class Source(BaseModel):
    id: str; title: str; url: str
    region: Optional[str] = None
    snippet: str = ""; date: Optional[str] = None; label: str = "OFFICIAL"


def strip_tracking_links(text: str) -> str:
    def clean(match):
        url = match[0].rstrip(".,;!")
        base, _, query = url.partition("?")
        params, hash_mark, fragment = query.partition("#")
        retained = [part for part in params.split("&") if part and not re.match(
            r"^(?:utm_.*|oai_link_source|fbclid|gclid|dclid|msclkid|igshid|mc_c[ie]d|trk|_ga)$",
            unquote_plus(part.partition("=")[0]), re.I)]
        return base + ("?" + "&".join(retained) if retained and not base.lower().startswith("tel:") else "") + hash_mark + fragment + match[0][len(url):]

    return re.sub(r'(?i)(?:(?:https?://|//|tel:)[^\s<>")\]]+?|(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s<>")\]]*?)?)\?[^\s<>")\]]+', clean, text)


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    profile_update: dict[str, Any] = {}
    profile: Optional[StudentProfile] = None
    auto_updated_fields: list[str] = []
