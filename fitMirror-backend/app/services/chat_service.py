"""AI 客服消息处理：意图路由、商品介绍、试穿、发图识货与 LangGraph 兜底。

文本消息路由优先级（由高到低）：
  1. 试穿关键词 → start_tryon_for_sku
  2. 商品介绍 → build_product_intro_*
  3. 浏览目录 → build_catalog
  4. FAQ 关键词 → RagService
  5. LangGraph 闲聊（cs_graph）

图文消息：dHash 精确匹配 → 相似款视觉匹配 → 回退文本路由。
返回格式统一为 {"reply": str, "metadata": dict}，metadata.type 驱动前端卡片渲染。
"""
import asyncio
import re
import uuid
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.graph.cs_graph import build_cs_graph
from app.graph.nodes.pipeline_nodes import extract_profile_from_text
from app.models.chat_history import ChatMessage, ChatSession, UserProfile
from app.models.sku import Sku
from app.services.catalog_service import build_catalog, match_image_to_sku
from app.services.similar_product_service import find_similar_product, wants_similar_match
from app.services.tryon_image_service import build_tryon_metadata, get_tryon_gallery
from app.utils.path_tool import UPLOADS_DIR, path_exists, resolve_storage_path, storage_url as path_storage_url

_cs_graph = None

DEFAULT_HEIGHT_CM = 165.0
DEFAULT_WEIGHT_KG = 55.0

WELCOME_MESSAGE = (
    "亲亲，我在哦～当前人工客服不在线，我是 AI 智能助手，可以帮您：\n"
    "· 商品咨询与尺码推荐\n"
    "· 发货/退换货查询\n"
    "· 虚拟试穿效果图\n"
    "· 搭配建议\n"
    "直接输入您的问题就可以啦～"
)


def get_cs_graph():
    global _cs_graph
    if _cs_graph is None:
        _cs_graph = build_cs_graph()
    return _cs_graph


def sku_image_url(sku_id: str) -> str:
    return f"/api/sku/{sku_id}/image"


def storage_url(file_path: str) -> str | None:
    return path_storage_url(file_path)


def tryon_image_url(sku_id: str) -> str:
    return f"/api/sku/{sku_id}/tryon-image"


def parse_body_from_model_attrs(model_attrs: str) -> dict:
    h = w = None
    if model_attrs:
        hm = re.search(r"身高\s*(\d{2,3})\s*cm", model_attrs, re.I)
        wm = re.search(r"体重\s*(\d{2,3})\s*kg", model_attrs, re.I)
        if hm:
            h = float(hm.group(1))
        if wm:
            w = float(wm.group(1))
    return {
        "height_cm": h or DEFAULT_HEIGHT_CM,
        "weight_kg": w or DEFAULT_WEIGHT_KG,
    }


def resolve_user_body(profile: UserProfile | None, sku: Sku | None = None) -> dict:
    h = profile.height_cm if profile and profile.height_cm else None
    w = profile.weight_kg if profile and profile.weight_kg else None
    defaults = parse_body_from_model_attrs(sku.model_attrs if sku else "")
    return {
        "height_cm": h or defaults["height_cm"],
        "weight_kg": w or defaults["weight_kg"],
        # is_default：True 表示用的是 SKU 模特参考身材，而非用户自己填的档案
        "is_default": not (h and w),
    }


async def find_sku_from_context(db: AsyncSession, session_id: str) -> Sku | None:
    """从最近会话消息中查找已讨论过的商品（用于试穿等后续操作）。"""
    history = await get_history(db, session_id)
    for m in reversed(history):
        meta = m.metadata_ or {}
        sku_id = meta.get("sku_id")
        if sku_id:
            sku = await db.get(Sku, sku_id)
            if sku:
                return sku
    return None


async def invoke_cs_graph(state: dict, config: dict) -> dict:
    """在线程池中执行 LangGraph，避免阻塞 asyncio 事件循环。"""
    graph = get_cs_graph()
    return await asyncio.to_thread(graph.invoke, state, config)


async def find_sku_by_text(db: AsyncSession, text: str) -> Sku | None:
    """从用户文本中识别提到的商品（名称/货号子串匹配），命中则返回 Sku。"""
    # 拉取全店商品目录；items 按 created_at 降序，先遍历较新的 SKU
    catalog = await build_catalog(db)
    # 货号匹配用：英文货号统一转小写，避免 DRESS-001 / dress-001 不一致
    text_lower = text.lower()

    for item in catalog["items"]:
        # name：展示名，如「碎花连衣裙」；命中规则为 name in text（区分大小写）
        name = item.get("name") or ""
        # sku_code：货号，如「DRESS-001」；命中规则为忽略大小写的子串匹配
        code = item.get("sku_code") or ""

        if name and name in text:
            # item["id"] 是 Sku 主键，再查库拿完整 ORM（含 model_attrs、图片路径等）
            return await db.get(Sku, item["id"])
        if code and code.lower() in text_lower:
            return await db.get(Sku, item["id"])

    # 名称和货号均未命中
    return None


def build_product_intro_meta(sku: Sku, body: dict | None = None) -> dict:
    """构建商品介绍卡片的 metadata，含 actions 供前端渲染操作按钮。"""
    has_image = path_exists(sku.source_image_path)
    body = body or parse_body_from_model_attrs(sku.model_attrs)
    return {
        "type": "product_intro",  # 前端据此渲染商品卡片（区别于 faq/catalog/tryon_result）
        "sku_id": sku.id,
        "sku_code": sku.sku_code,
        "name": sku.name or sku.sku_code,
        "category": sku.category or "",
        "style": sku.style or "",
        "image_url": sku_image_url(sku.id) if has_image else None,
        "default_body": body,  # 试穿参考身材，无用户档案时用 SKU 模特默认值
        "actions": [  # 卡片底部按钮：tryon=触发试穿，message=自动发送预设文本
            {"type": "tryon", "label": "查看上身效果图", "sku_id": sku.id},
            {"type": "message", "label": "适合什么尺码？", "text": f"我想买{sku.name}，适合什么尺码？"},
            {"type": "message", "label": "搭配建议", "text": f"{sku.name}有什么搭配建议？"},
        ],
    }


def build_product_intro_reply(sku: Sku, body: dict) -> str:
    name = sku.name or sku.sku_code
    lines = [
        f"亲亲，为您介绍 **{name}**（{sku.category or '未分类'}）～",
        f"· 货号：**{sku.sku_code}**",
    ]
    if sku.style:
        lines.append(f"· 风格：{sku.style}")
    if sku.model_attrs:
        lines.append(f"· 参考模特：{sku.model_attrs}")
    lines.append(f"\n标准身材参考：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**")
    lines.append("点击下方「查看上身效果图」可预览试穿效果～")
    return "\n".join(lines)


def build_similar_product_meta(sku: Sku, body: dict, *, similarity: float | None = None, reason: str = "") -> dict:
    meta = build_product_intro_meta(sku, body)
    meta["type"] = "similar_product"
    if similarity is not None:
        meta["similarity"] = round(similarity, 2)
    if reason:
        meta["match_reason"] = reason
    meta["actions"] = [
        {"type": "tryon", "label": "看看上身效果", "sku_id": sku.id},
        {"type": "message", "label": "就这件，帮我试穿", "text": f"我想试穿{sku.name}"},
        {"type": "message", "label": "适合什么尺码？", "text": f"{sku.name}适合什么尺码？"},
        {"type": "message", "label": "有什么搭配建议？", "text": f"{sku.name}有什么搭配建议？"},
    ]
    return meta


def build_similar_product_reply(sku: Sku, body: dict, *, user_text: str = "", reason: str = "") -> str:
    name = sku.name or sku.sku_code
    intro = f"亲亲，您发的这件我看啦～店里有一款 **{name}** 跟它挺像的！"
    if user_text and wants_similar_match(user_text):
        intro = f"亲亲，按您说的「{user_text}」，我在店里找到了一款挺像的 **{name}**～"

    lines = [intro, ""]
    if reason:
        lines.append(f"· {reason}")
    else:
        if sku.style:
            lines.append(f"· 风格：{sku.style}")
        if sku.category:
            lines.append(f"· 品类：{sku.category}")

    lines.extend([
        f"· 货号 **{sku.sku_code}**，店里现货可咨询",
        f"\n标准身材参考：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**",
        "\n要不要先点「看看上身效果」预览一下？喜欢的话我可以帮您推荐尺码和搭配哦～",
    ])
    return "\n".join(lines)


async def create_session(db: AsyncSession, user_id: str = "guest", title: str = "新的对话") -> ChatSession:
    session = ChatSession(id=uuid.uuid4().hex, user_id=user_id, title=title)
    db.add(session)
    await db.flush()
    await save_message(db, session.id, "assistant", WELCOME_MESSAGE)
    return session


async def list_sessions(db: AsyncSession, user_id: str = "guest") -> list[ChatSession]:
    result = await db.execute(
        select(ChatSession).where(ChatSession.user_id == user_id).order_by(ChatSession.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_history(db: AsyncSession, session_id: str) -> list[ChatMessage]:
    result = await db.execute(
        select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.created_at)
    )
    return list(result.scalars().all())


async def save_message(db: AsyncSession, session_id: str, role: str, content: str, metadata: dict | None = None):
    msg = ChatMessage(session_id=session_id, role=role, content=content, metadata_=metadata)
    db.add(msg)
    await db.flush()
    return msg


async def get_user_profile(db: AsyncSession, user_id: str) -> UserProfile | None:
    return await db.get(UserProfile, user_id)


async def upsert_profile(db: AsyncSession, user_id: str, height_cm: float | None, weight_kg: float | None) -> UserProfile:
    profile = await db.get(UserProfile, user_id)
    if not profile:
        profile = UserProfile(user_id=user_id)
        db.add(profile)
    if height_cm is not None:
        profile.height_cm = height_cm
    if weight_kg is not None:
        profile.weight_kg = weight_kg
    await db.flush()
    return profile


async def delete_session(db: AsyncSession, session_id: str, user_id: str = "guest") -> bool:
    session = await db.get(ChatSession, session_id)
    if not session or session.user_id != user_id:
        return False
    await db.delete(session)
    await db.flush()
    return True


async def introduce_product(db: AsyncSession, session_id: str, user_id: str, sku_id: str) -> dict:
    sku = await db.get(Sku, sku_id)
    if not sku:
        reply = "亲亲，未找到该商品，请从右侧商品目录重新选择哦～"
        meta = {"type": "text"}
        await save_message(db, session_id, "assistant", reply, metadata=meta)
        return {"reply": reply, "metadata": meta}

    profile = await get_user_profile(db, user_id)
    body = resolve_user_body(profile, sku)
    name = sku.name or sku.sku_code
    user_text = f"介绍一下 {name}"
    await save_message(db, session_id, "user", user_text)
    reply = build_product_intro_reply(sku, body)
    meta = build_product_intro_meta(sku, parse_body_from_model_attrs(sku.model_attrs))
    await save_message(db, session_id, "assistant", reply, metadata=meta)
    return {"reply": reply, "metadata": meta}


async def process_chat_message(
    db: AsyncSession, session_id: str, user_id: str, content: str, *, skip_user_save: bool = False
) -> dict:
    """处理纯文本消息，按关键词优先级路由到试穿/介绍/目录/FAQ/LangGraph。"""
    session = await db.get(ChatSession, session_id)
    if session and session.title == "新的对话":
        session.title = content[:20] + ("..." if len(content) > 20 else "")

    if not skip_user_save:
        await save_message(db, session_id, "user", content)

    # 试穿意图：关键词命中后从文本或会话上下文定位 SKU
    tryon_kw = ("试穿", "试试", "上身", "效果图", "穿搭", "穿上")
    if any(k in content for k in tryon_kw):
        sku = await find_sku_by_text(db, content) or await find_sku_from_context(db, session_id)
        if sku:
            return await start_tryon_for_sku(
                db, session_id, user_id, sku.id, skip_user_save=True,
            )

    intro_kw = ("介绍一下", "介绍", "这个商品")
    sku_in_text = await find_sku_by_text(db, content)
    wants_intro = any(k in content for k in intro_kw) or (("这款" in content or "这件" in content) and sku_in_text)
    if wants_intro:
        sku = sku_in_text
        if sku:
            profile = await get_user_profile(db, user_id)
            body = resolve_user_body(profile, sku)
            reply = build_product_intro_reply(sku, body)
            meta = build_product_intro_meta(sku, parse_body_from_model_attrs(sku.model_attrs))
            await save_message(db, session_id, "assistant", reply, metadata=meta)
            return {"reply": reply, "metadata": meta}

    browse_exact = ("有哪些商品", "有什么商品", "店里有什么", "店铺商品", "女装有哪些", "衣服有哪些", "商品列表", "全部商品")
    browse_partial = ("裤子推荐", "有什么裤子", "推荐裤子", "有哪些裤子", "男装有哪些", "有什么推荐")
    if any(k in content for k in browse_exact) or any(k in content for k in browse_partial):
        cat = await build_catalog(db)
        lines = [f"亲亲，店里目前有 **{cat['total']}** 款商品哦～"]
        for g in cat["categories"][:8]:
            names = "、".join(i["name"] for i in g["items"][:4])
            lines.append(f"· **{g['name']}**（{g['count']}款）：{names}")
        lines.append("\n右侧可浏览商品图，点击即可咨询；也可直接发商品图片给我识别～")
        reply = "\n".join(lines)
        meta = {
            "type": "catalog",  # 前端展示类目摘要，引导用户去右侧面板浏览
            "categories": [{"name": g["name"], "count": g["count"]} for g in cat["categories"]],
            "actions": [
                {"type": "message", "label": "虚拟试穿效果图", "text": "我想试穿这件衣服"},
                {"type": "message", "label": "发货查询", "text": "几天发货？"},
            ],
        }
        await save_message(db, session_id, "assistant", reply, metadata=meta)
        return {"reply": reply, "metadata": meta}

    faq_kw = ("退货", "退换", "政策", "发货", "物流", "几天", "运费", "保修", "售后", "尺码表", "包邮", "换货", "退款")
    if any(k in content for k in faq_kw):
        from app.rag.rag_service import RagService

        answer = await RagService().aquery(content)
        if "暂未找到相关知识库" not in answer:
            meta = {"type": "faq"}
            await save_message(db, session_id, "assistant", answer, metadata=meta)
            return {"reply": answer, "metadata": meta}

    history = await get_history(db, session_id)
    profile = await get_user_profile(db, user_id)
    messages = []
    for m in history:
        if m.role in ("user", "human"):
            messages.append(HumanMessage(content=m.content))
        else:
            messages.append(AIMessage(content=m.content))

    config = {"configurable": {"thread_id": session_id}}
    state = {
        "thread_id": session_id,
        "messages": messages,
        "user_profile": {
            "height_cm": profile.height_cm if profile else None,
            "weight_kg": profile.weight_kg if profile else None,
        },
    }
    result = await invoke_cs_graph(state, config)
    reply = result.get("reply_text", "抱歉，我暂时无法回答。")

    if result.get("user_profile"):
        p = result["user_profile"]
        await upsert_profile(db, user_id, p.get("height_cm"), p.get("weight_kg"))

    await save_message(db, session_id, "assistant", reply, metadata={"type": "text"})
    return {"reply": reply, "metadata": {"type": "text"}}


async def process_combined_message(
    db: AsyncSession,
    session_id: str,
    user_id: str,
    content: str = "",
    image_bytes: bytes | None = None,
    filename: str = "paste.png",
) -> dict:
    """处理图文组合消息：先 dHash 同款识别，再相似款推荐，最后回退文本路由。"""
    session = await db.get(ChatSession, session_id)
    text = (content or "").strip()
    img_url = None

    if image_bytes:
        chat_dir = UPLOADS_DIR / "chat" / session_id
        chat_dir.mkdir(parents=True, exist_ok=True)
        safe_name = f"{uuid.uuid4().hex[:8]}_{Path(filename).name}"
        img_path = chat_dir / safe_name
        img_path.write_bytes(image_bytes)
        img_url = f"/storage/uploads/chat/{session_id}/{safe_name}"

    if session and session.title == "新的对话":
        session.title = text[:20] if text else "图片咨询"

    user_content = text or ("[图片]" if image_bytes else "")
    user_meta = {}
    if img_url:
        user_meta = {"type": "image", "image_url": img_url}
        if text:
            user_meta["text"] = text
    await save_message(db, session_id, "user", user_content, metadata=user_meta or None)

    if image_bytes:
        result = await match_image_to_sku(db, image_bytes)
        # match：dHash 同款识别结果，含 id、distance（汉明距离，越小越像，≤12 视为同款）
        match = result.get("match")
        # similar_intent：用户是否在找「类似/同款」而非认店内已有商品（如「有类似的衣服吗」）
        similar_intent = wants_similar_match(text)

        # 非「找类似」意图时优先做同款 dHash 精确匹配
        if match and not similar_intent:
            sku = await db.get(Sku, match["id"])
            if sku:
                profile = await get_user_profile(db, user_id)
                body = resolve_user_body(profile, sku)
                prefix = f"根据您发送的图片，" if not text else f"结合您的描述「{text}」，"
                reply = (
                    f"亲亲，{prefix}识别到是 **{sku.name}**（{sku.category}）哦～\n"
                    f"货号 **{sku.sku_code}**，是我们店里的正品。\n"
                    f"标准身材参考：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**"
                )
                meta = build_product_intro_meta(sku, parse_body_from_model_attrs(sku.model_attrs))
                meta["type"] = "product_match"  # 发图命中店内正品，卡片样式与 product_intro 类似
                meta["distance"] = match.get("distance")  # 匹配可信度，前端可选展示
                await save_message(db, session_id, "assistant", reply, metadata=meta)
                return {"reply": reply, "metadata": meta}

        # 同款未命中或用户明确要找类似款 → 视觉模型 + 启发式推荐
        similar = await find_similar_product(db, image_bytes)
        if similar and similar.get("id"):
            sku = await db.get(Sku, similar["id"])
            if sku:
                profile = await get_user_profile(db, user_id)
                body = resolve_user_body(profile, sku)
                reason = similar.get("reason") or ""  # 推荐理由，如「同为碎花连衣裙」
                reply = build_similar_product_reply(sku, body, user_text=text, reason=reason)
                meta = build_similar_product_meta(
                    sku, parse_body_from_model_attrs(sku.model_attrs),
                    similarity=similar.get("similarity"),  # 0~1 相似度，供前端展示
                    reason=reason,
                )
                if similar.get("distance") is not None:
                    meta["distance"] = similar["distance"]
                meta["match_method"] = similar.get("method")  # vision / heuristic，匹配算法来源
                await save_message(db, session_id, "assistant", reply, metadata=meta)
                return {"reply": reply, "metadata": meta}

        if text:
            return await process_chat_message(db, session_id, user_id, text, skip_user_save=True)

        reply = "亲亲，您发的图我在店里找了一圈，暂时没有特别像的款式呢～可以看看右侧商品目录，或告诉我想要什么风格（碎花/纯色、连衣裙/上衣等），我帮您挑～"
        meta = {"type": "text", "no_match": True}
        await save_message(db, session_id, "assistant", reply, metadata=meta)
        return {"reply": reply, "metadata": meta}

    if text:
        return await process_chat_message(db, session_id, user_id, text, skip_user_save=True)

    reply = "亲亲，请发送文字或图片哦～"
    meta = {"type": "text"}
    await save_message(db, session_id, "assistant", reply, metadata=meta)
    return {"reply": reply, "metadata": meta}


async def process_image_message(
    db: AsyncSession,
    session_id: str,
    user_id: str,
    image_bytes: bytes,
    filename: str = "paste.png",
    content: str = "",
) -> dict:
    return await process_combined_message(db, session_id, user_id, content, image_bytes, filename)


async def start_tryon_for_sku(
    db: AsyncSession,
    session_id: str,
    user_id: str,
    sku_id: str,
    *,
    skip_user_save: bool = False,
) -> dict:
    sku = await db.get(Sku, sku_id)
    if not sku:
        return {"reply": "亲亲，未找到该商品，请重新选择。", "metadata": {"type": "text"}}

    profile = await get_user_profile(db, user_id)
    body = resolve_user_body(profile, sku)
    name = sku.name or sku.sku_code

    gallery = await get_tryon_gallery(db, sku_id)
    if gallery:
        body_note = "（使用您的身材数据）" if not body["is_default"] else "（使用运营台默认标准身材）"
        primary = gallery[0]  # 优先 M 系列模特上身图，无则回退 H 主图
        if primary.is_model_shot:
            reply = (
                f"亲亲，这是 **{name}** 的模特上身效果图{body_note}～\n"
                f"参考身材：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**"
            )
        else:
            reply = (
                f"亲亲，**{name}** 暂未生成模特上身图，先为您展示主图参考{body_note}～\n"
                f"参考身材：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**\n"
                "完整模特效果图可在运营台生成后查看。"
            )
        meta = build_tryon_metadata(sku_id, name, body, gallery)
        if not skip_user_save:
            await save_message(
                db, session_id, "user", f"[试穿] {name}",
                metadata={"type": "action", "action": "tryon", "sku_id": sku_id},
            )
        await save_message(db, session_id, "assistant", reply, metadata=meta)
        return {"reply": reply, "metadata": meta}

    body_note = "（使用您的身材数据）" if not body["is_default"] else "（使用运营台默认标准身材）"
    reply = (
        f"亲亲，**{name}** 的虚拟试穿效果图{body_note}～\n"
        f"参考身材：身高 **{int(body['height_cm'])}cm** / 体重 **{int(body['weight_kg'])}kg**\n"
        "运营台尚未生成模特上身图，请先在运营台完成「生成图片」后再查看试穿效果。"
    )
    meta = {
        "type": "tryon_result",  # 前端渲染试穿图画廊
        "sku_id": sku_id,
        "sku_name": name,
        "image_url": None,  # 主图 URL，无图时为 None
        "gallery_urls": [],  # 多张上身图 URL 列表（M1-M5 等）
        "is_model_shot": False,  # False 表示还没有真正的模特上身图
        "body": body,
        "pending_generation": True,  # 提示用户需先在运营台出图
        "actions": [
            {"type": "message", "label": "适合什么尺码？", "text": f"我想买{name}，适合什么尺码？"},
        ],
    }
    if not skip_user_save:
        await save_message(
            db, session_id, "user", f"[试穿] {name}",
            metadata={"type": "action", "action": "tryon", "sku_id": sku_id},
        )
    await save_message(db, session_id, "assistant", reply, metadata=meta)
    return {"reply": reply, "metadata": meta}
