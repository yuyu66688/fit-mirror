from pydantic import BaseModel, Field


class SkuCreateResponse(BaseModel):
    id: str
    sku_code: str


class GenerationStartRequest(BaseModel):
    sku_id: str
    mode: str = "hero"
    stop_at: str = "campaign"


class GenerationResumeRequest(BaseModel):
    job_id: str
    action: str = "confirm"


class GenerationEnsureRequest(BaseModel):
    sku_id: str
    node: str = "campaign"
    mode: str = "hero"


class ChatSessionCreate(BaseModel):
    user_id: str = "guest"
    title: str = "新的对话"


class ChatMessageRequest(BaseModel):
    session_id: str
    user_id: str = "guest"
    content: str


class UserProfileUpdate(BaseModel):
    user_id: str = "guest"
    height_cm: float | None = None
    weight_kg: float | None = None
