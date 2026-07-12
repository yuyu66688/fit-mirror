from collections import defaultdict
from app.utils.path_tool import path_exists, resolve_storage_path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sku import Sku
from app.services.image_similarity import compute_dhash


def _image_url(sku_id: str) -> str:
    return f"/api/sku/{sku_id}/image"


async def ensure_sku_hash(db: AsyncSession, sku: Sku) -> str | None:
    meta = dict(sku.metadata_ or {})
    if meta.get("image_hash"):
        return meta["image_hash"]
    path = resolve_storage_path(sku.source_image_path)
    if not path or not path.exists():
        return None
    try:
        h = compute_dhash(path=str(path))
        meta["image_hash"] = h
        sku.metadata_ = meta
        await db.flush()
        return h
    except Exception:
        return None


async def build_catalog(db: AsyncSession) -> dict:
    result = await db.execute(select(Sku).order_by(Sku.created_at.desc()))
    skus = list(result.scalars().all())
    by_category: dict[str, list] = defaultdict(list)
    all_items = []
    hash_candidates = []

    for sku in skus:
        img_hash = await ensure_sku_hash(db, sku)
        has_image = path_exists(sku.source_image_path)
        item = {
            "id": sku.id,
            "sku_code": sku.sku_code,
            "name": sku.name or sku.sku_code,
            "category": sku.category or "未分类",
            "style": sku.style,
            "status": sku.status,
            "image_url": _image_url(sku.id) if has_image else None,
            "image_hash": img_hash,
        }
        cat = sku.category.split("/")[0] if sku.category and "/" in sku.category else (sku.category or "未分类")
        by_category[cat].append(item)
        all_items.append(item)
        if img_hash:
            hash_candidates.append(item)

    categories = [
        {"name": k, "count": len(v), "items": v}
        for k, v in sorted(by_category.items(), key=lambda x: -len(x[1]))
    ]
    return {
        "total": len(all_items),
        "categories": categories,
        "items": all_items,
        "hash_index": hash_candidates,
    }


async def match_image_to_sku(db: AsyncSession, image_bytes: bytes) -> dict:
    from app.services.image_similarity import find_best_match

    catalog = await build_catalog(db)
    query_hash = compute_dhash(image_bytes=image_bytes)
    match = find_best_match(query_hash, catalog["hash_index"])
    return {"query_hash": query_hash, "match": match, "catalog_total": catalog["total"]}
