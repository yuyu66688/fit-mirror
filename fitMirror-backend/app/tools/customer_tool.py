"""Customer-service tools exposed to the LangGraph agent."""

from __future__ import annotations

import re
from asyncio import Lock
from typing import TypedDict

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from sqlalchemy.ext.asyncio import AsyncSession

from app.graph.state import FitMirrorState
from app.models.chat_history import UserProfile
from app.rag.rag_service import RagService
from app.services.catalog_service import build_catalog


class CustomerServiceContext(TypedDict):
    """Trusted request context supplied by the application, never by the LLM."""

    db: AsyncSession
    db_lock: Lock
    user_id: str


CustomerToolRuntime = ToolRuntime[CustomerServiceContext, FitMirrorState]


@tool
async def search_faq(query: str) -> str:
    """查询退换货、退款、物流、发货、运费、售后、保修或尺码等店铺 FAQ；仅在需要店铺知识时调用。"""

    return await RagService().aquery(query)


def _query_terms(query: str) -> set[str]:
    """Extract useful Latin words and Chinese bigrams for lightweight catalog ranking."""

    normalized = query.lower().strip()
    terms = set(re.findall(r"[a-z0-9][a-z0-9_-]+", normalized))
    chinese_runs = re.findall(r"[\u4e00-\u9fff]+", normalized)
    stop_words = {"帮我", "给我", "找一", "一件", "一个", "适合", "穿的", "有没有", "商品"}
    for run in chinese_runs:
        terms.update(run[index : index + 2] for index in range(max(0, len(run) - 1)))
    return {term for term in terms if term not in stop_words}


def _rank_products(query: str, items: list[dict], limit: int = 8) -> list[dict]:
    terms = _query_terms(query)
    ranked: list[tuple[int, int, dict]] = []
    for index, item in enumerate(items):
        searchable = " ".join(
            str(item.get(field) or "")
            for field in ("sku_code", "name", "category", "style")
        ).lower()
        score = sum(1 for term in terms if term in searchable)
        ranked.append((score, -index, item))

    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    matched = [item for score, _, item in ranked if score > 0]
    # If requested attributes are absent from catalog data, return a bounded sample
    # so the model can explain the closest alternatives instead of inventing stock.
    return (matched or [item for _, _, item in ranked])[:limit]


@tool
async def search_product(query: str, runtime: CustomerToolRuntime) -> dict:
    """按用户的自然语言条件搜索店内商品；用户询问推荐、品类、款式、颜色或具体货号时调用。"""

    async with runtime.context["db_lock"]:
        catalog = await build_catalog(runtime.context["db"])
    matches = _rank_products(query, catalog["items"])
    return {
        "query": query,
        "catalog_total": catalog["total"],
        "match_count": len(matches),
        "matches": [
            {
                "id": item.get("id"),
                "sku_code": item.get("sku_code"),
                "name": item.get("name"),
                "category": item.get("category"),
                "style": item.get("style"),
                "status": item.get("status"),
                "image_url": item.get("image_url"),
            }
            for item in matches
        ],
    }


@tool
async def get_user_profile(runtime: CustomerToolRuntime) -> dict:
    """读取当前用户已保存的身高和体重；仅在尺码或试穿需要且对话中未提供资料时调用。"""

    async with runtime.context["db_lock"]:
        profile = await runtime.context["db"].get(UserProfile, runtime.context["user_id"])
    return {
        "found": profile is not None,
        "height_cm": profile.height_cm if profile else None,
        "weight_kg": profile.weight_kg if profile else None,
    }


CUSTOMER_TOOLS = [search_faq, search_product, get_user_profile]
