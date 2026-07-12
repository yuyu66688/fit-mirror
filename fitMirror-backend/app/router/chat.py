import asyncio
import json

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import rate_limit
from app.core.success_response import success_response
from app.db.db_config import AsyncSessionLocal, get_db
from app.schemas.models import ChatMessageRequest, ChatSessionCreate, UserProfileUpdate
from app.services import chat_service
from app.services.catalog_service import build_catalog

chat_router = APIRouter(prefix="/api/chat", tags=["chat"])


@chat_router.post("/session")
async def create_session(body: ChatSessionCreate, db: AsyncSession = Depends(get_db)):
    s = await chat_service.create_session(db, body.user_id, body.title)
    return success_response(data={"session_id": s.id, "title": s.title})


@chat_router.get("/sessions")
async def list_sessions(user_id: str = "guest", db: AsyncSession = Depends(get_db)):
    sessions = await chat_service.list_sessions(db, user_id)
    return success_response(data=[
        {"id": s.id, "title": s.title, "updated_at": s.updated_at.isoformat() if s.updated_at else None}
        for s in sessions
    ])


@chat_router.delete("/session/{session_id}")
async def delete_session(session_id: str, user_id: str = "guest", db: AsyncSession = Depends(get_db)):
    ok = await chat_service.delete_session(db, session_id, user_id)
    if not ok:
        return success_response(message="会话不存在", data=None)
    return success_response(message="已删除")


@chat_router.get("/session/{session_id}/history")
async def session_history(session_id: str, db: AsyncSession = Depends(get_db)):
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


@chat_router.get("/catalog")
async def get_catalog(db: AsyncSession = Depends(get_db)):
    catalog = await build_catalog(db)
    return success_response(data={
        "total": catalog["total"],
        "categories": catalog["categories"],
        "items": catalog["items"],
    })


@chat_router.post("/message")
async def send_message(body: ChatMessageRequest, db: AsyncSession = Depends(get_db)):
    result = await chat_service.process_chat_message(db, body.session_id, body.user_id, body.content)
    return success_response(data=result)


@chat_router.post("/message/image")
async def send_image_message(
    session_id: str = Form(...),
    user_id: str = Form("guest"),
    content: str = Form(""),
    image: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read()
    result = await chat_service.process_combined_message(
        db, session_id, user_id, content, image_bytes, image.filename or "upload.png"
    )
    return success_response(data=result)


@chat_router.post("/message/compose")
async def send_compose_message(
    session_id: str = Form(...),
    user_id: str = Form("guest"),
    content: str = Form(""),
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read() if image else None
    filename = image.filename if image else "paste.png"
    result = await chat_service.process_combined_message(
        db, session_id, user_id, content, image_bytes, filename
    )
    return success_response(data=result)


@chat_router.post("/product/{sku_id}")
async def introduce_product(
    sku_id: str,
    session_id: str = Form(...),
    user_id: str = Form("guest"),
    db: AsyncSession = Depends(get_db),
):
    result = await chat_service.introduce_product(db, session_id, user_id, sku_id)
    return success_response(data=result)


@chat_router.post("/tryon")
async def start_tryon(
    session_id: str = Form(...),
    user_id: str = Form("guest"),
    sku_id: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    result = await chat_service.start_tryon_for_sku(db, session_id, user_id, sku_id)
    return success_response(data=result)


@chat_router.post("/message/stream")
async def send_message_stream(body: ChatMessageRequest, db: AsyncSession = Depends(get_db)):
    async def gen():
        yield f"data: {json.dumps({'type': 'thinking', 'content': '处理中...'}, ensure_ascii=False)}\n\n"
        result = await chat_service.process_chat_message(db, body.session_id, body.user_id, body.content)
        reply = result.get("reply", "")
        for ch in reply:
            yield f"data: {json.dumps({'type': 'response', 'content': ch}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@chat_router.put("/profile")
async def update_profile(body: UserProfileUpdate, db: AsyncSession = Depends(get_db)):
    p = await chat_service.upsert_profile(db, body.user_id, body.height_cm, body.weight_kg)
    return success_response(data={"height_cm": p.height_cm, "weight_kg": p.weight_kg})
