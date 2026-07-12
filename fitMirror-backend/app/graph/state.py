from typing import Annotated, Optional, TypedDict

from langgraph.graph.message import add_messages


class FitMirrorState(TypedDict, total=False):
    thread_id: str
    sku_id: Optional[str]
    job_id: Optional[str]
    messages: Annotated[list, add_messages]
    product_json: Optional[dict]
    campaign_json: Optional[dict]
    prompts_json: Optional[dict]
    user_profile: Optional[dict]
    intent: Optional[str]
    missing_fields: list[str]
    generated_image_paths: list[str]
    current_stage: str
    current_node: str
    generation_mode: str
    stop_at_stage: int
    awaiting_confirm: Optional[str]
    reply_text: str
    error: Optional[str]
    workspace_path: str
