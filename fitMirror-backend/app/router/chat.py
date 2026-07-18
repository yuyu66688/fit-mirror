"""AI 客服 API：会话管理、文本/图文消息、商品目录、虚拟试穿与用户档案。"""
"""AI 客服 API：会话管理、文本/图文消息、商品目录、虚拟试穿与用户档案。"""
import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import rate_limit
from app.core.success_response import success_response
from app.db.db_config import AsyncSessionLocal, get_db
from app.schemas.models import ChatMessageRequest, ChatSessionCreate, UserProfileUpdate
from app.services import chat_service
from app.services.catalog_service import build_catalog

chat_router = APIRouter(prefix="/api/chat", tags=["chat"])


@chat_router.post(
    "/session",
    summary="创建客服会话",
    description="创建新的 AI 客服对话，自动写入欢迎语。返回 `session_id` 供后续发消息使用。",
)
async def create_session(body: ChatSessionCreate, db: AsyncSession = Depends(get_db)):
    s = await chat_service.create_session(db, body.user_id, body.title)
    return success_response(data={"session_id": s.id, "title": s.title})


@chat_router.get(
    "/sessions",
    summary="会话列表",
    description="按用户 ID 查询历史会话，按最近更新时间倒序。",
)
async def list_sessions(
    user_id: Annotated[str, Query(description="用户标识")] = "guest",
    db: AsyncSession = Depends(get_db),
):
    sessions = await chat_service.list_sessions(db, user_id)
    return success_response(data=[
        {"id": s.id, "title": s.title, "updated_at": s.updated_at.isoformat() if s.updated_at else None}
        for s in sessions
    ])


@chat_router.delete(
    "/session/{session_id}",
    summary="删除会话",
    description="删除指定会话及其全部消息记录。",
)
async def delete_session(
    session_id: Annotated[str, Path(description="会话 ID")],
    user_id: Annotated[str, Query(description="用户标识，用于校验归属")] = "guest",
    db: AsyncSession = Depends(get_db),
):
    ok = await chat_service.delete_session(db, session_id, user_id)
    if not ok:
        return success_response(message="会话不存在", data=None)
    return success_response(message="已删除")


@chat_router.get(
    "/session/{session_id}/history",
    summary="会话消息历史",
    description="获取会话内全部消息，含 `metadata`（商品卡片、试穿图、操作按钮等）。",
)
async def session_history(
    session_id: Annotated[str, Path(description="会话 ID")],
    db: AsyncSession = Depends(get_db),
):
    msgs = await chat_service.get_history(db, session_id)
    return success_response(data=[
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "metadata": m.metadata_ or {},
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in msgs
    ])


@chat_router.get(
    "/catalog",
    summary="店铺商品目录",
    description="返回按类目分组的 SKU 列表，含图片 URL 与感知哈希，供客服侧商品面板与发图匹配使用。",
)
async def get_catalog(db: AsyncSession = Depends(get_db)):
    catalog = await build_catalog(db)
    return success_response(data={
        "total": catalog["total"],
        "categories": catalog["categories"],
        "items": catalog["items"],
    })


@chat_router.post(
    "/message",
    summary="发送文本消息",
    description=(
        "处理用户文本输入。自动识别意图：FAQ 知识库问答、虚拟试穿、商品浏览、"
        "商品介绍或 LangGraph 闲聊。返回 AI 回复与 `metadata`（类型、操作按钮等）。"
    ),
)
async def send_message(body: ChatMessageRequest, db: AsyncSession = Depends(get_db)):
    result = await chat_service.process_chat_message(db, body.session_id, body.user_id, body.content)
    return success_response(data=result)


@chat_router.post(
    "/message/image",
    summary="发送图片消息",
    description="上传图片（可附带文字）。用于发图识货、相似款推荐等场景。限流：10 次/分钟。",
)
async def send_image_message(
    session_id: Annotated[str, Form(description="会话 ID")],
    user_id: Annotated[str, Form(description="用户标识")] = "guest",
    content: Annotated[str, Form(description="附带文字，如「有类似的衣服吗？」")] = "",
    image: UploadFile = File(..., description="图片文件"),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read()
    result = await chat_service.process_combined_message(
        db, session_id, user_id, content, image_bytes, image.filename or "upload.png"
    )
    return success_response(data=result)


@chat_router.post(
    "/message/compose",
    summary="发送图文组合消息",
    description=(
        "文本与图片可选组合发送（图片可为空）。客服页主发送接口。"
        "支持相似款视觉匹配、同款 dHash 识别、试穿引导等。"
    ),
)
async def send_compose_message(
    session_id: Annotated[str, Form(description="会话 ID")],
    user_id: Annotated[str, Form(description="用户标识")] = "guest",
    content: Annotated[str, Form(description="用户文本")] = "",
    image: UploadFile | None = File(None, description="可选图片"),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read() if image else None
    filename = image.filename if image else "paste.png"
    result = await chat_service.process_combined_message(
        db, session_id, user_id, content, image_bytes, filename
    )
    return success_response(data=result)


@chat_router.post(
    "/product/{sku_id}",
    summary="介绍指定商品",
    description="在会话中生成指定 SKU 的商品介绍回复，含尺码参考与「查看上身效果图」等操作按钮。",
)
async def introduce_product(
    sku_id: Annotated[str, Path(description="SKU ID")],
    session_id: Annotated[str, Form(description="会话 ID")],
    user_id: Annotated[str, Form(description="用户标识")] = "guest",
    db: AsyncSession = Depends(get_db),
):
    result = await chat_service.introduce_product(db, session_id, user_id, sku_id)
    return success_response(data=result)


@chat_router.post(
    "/tryon",
    summary="虚拟试穿",
    description=(
        "为指定 SKU 生成虚拟试穿回复。结合用户身材档案与 SKU 试穿图，"
        "返回 `tryon_result` 类型消息（含效果图画廊 URL）。"
    ),
)
async def start_tryon(
    session_id: Annotated[str, Form(description="会话 ID")],
    sku_id: Annotated[str, Form(description="要试穿的 SKU ID")],
    user_id: Annotated[str, Form(description="用户标识")] = "guest",
    db: AsyncSession = Depends(get_db),
):
    result = await chat_service.start_tryon_for_sku(db, session_id, user_id, sku_id)
    return success_response(data=result)


@chat_router.post(
    "/message/stream",
    summary="流式文本消息（SSE）",
    description="以 Server-Sent Events 逐字返回 AI 回复，用于打字机效果演示。",
    responses={200: {"description": "text/event-stream 事件流"}},
)
async def send_message_stream(body: ChatMessageRequest, db: AsyncSession = Depends(get_db)):
    async def gen():
        yield f"data: {json.dumps({'type': 'thinking', 'content': '处理中...'}, ensure_ascii=False)}\n\n"
        result = await chat_service.process_chat_message(db, body.session_id, body.user_id, body.content)
        reply = result.get("reply", "")
        for ch in reply:
            yield f"data: {json.dumps({'type': 'response', 'content': ch}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@chat_router.put(
    "/profile",
    summary="更新用户身材档案",
    description="保存用户身高体重，供虚拟试穿与尺码推荐使用。",
)
async def update_profile(body: UserProfileUpdate, db: AsyncSession = Depends(get_db)):
    p = await chat_service.upsert_profile(db, body.user_id, body.height_cm, body.weight_kg)
    return success_response(data={"height_cm": p.height_cm, "weight_kg": p.weight_kg})
