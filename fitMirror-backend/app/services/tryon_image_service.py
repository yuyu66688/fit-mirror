"""挑选适合虚拟试穿的模特上身图（优先 H3 / 套图 M 系列，排除纯商品详情图）。"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sku import GeneratedImage
from app.utils.path_tool import normalize_stored_path, path_exists, sku_workspace_dir, storage_url

# H3=模特上身；M*=套图模特；D5/D6=使用场景；其余 H 为商品主图兜底
TRYON_IMAGE_PRIORITY: tuple[str, ...] = (
    "H3",
    "M1", "M2", "M3", "M4", "M5",
    "D5", "D6",
    "H1", "H2", "H5",
)

MODEL_TRYON_CODES: frozenset[str] = frozenset({"H3", "M1", "M2", "M3", "M4", "M5", "D5", "D6"})


@dataclass
class TryonImageRef:
    sku_id: str
    image_code: str
    file_path: str
    job_id: str | None = None

    @property
    def is_model_shot(self) -> bool:
        return self.image_code in MODEL_TRYON_CODES

    def to_url(self) -> str | None:
        url = storage_url(self.file_path)
        if url:
            return url
        if self.job_id:
            return f"/api/images/{self.job_id}/{self.image_code}"
        return f"/api/sku/{self.sku_id}/tryon-image?code={self.image_code}"


def _from_generated(sku_id: str, img: GeneratedImage) -> TryonImageRef:
    return TryonImageRef(
        sku_id=sku_id,
        image_code=img.image_code,
        file_path=img.file_path,
        job_id=img.job_id,
    )


async def collect_tryon_candidates(db: AsyncSession, sku_id: str) -> list[TryonImageRef]:
    result = await db.execute(select(GeneratedImage).where(GeneratedImage.sku_id == sku_id))
    by_code: dict[str, TryonImageRef] = {}
    for img in result.scalars().all():
        if not path_exists(img.file_path):
            continue
        if img.image_code not in by_code:
            by_code[img.image_code] = _from_generated(sku_id, img)

    ws = sku_workspace_dir(sku_id)
    for code in TRYON_IMAGE_PRIORITY:
        if code in by_code:
            continue
        p = ws / f"{code}.png"
        if path_exists(p):
            by_code[code] = TryonImageRef(
                sku_id=sku_id,
                image_code=code,
                file_path=normalize_stored_path(p),
                job_id=None,
            )

    ordered: list[TryonImageRef] = []
    for code in TRYON_IMAGE_PRIORITY:
        if code in by_code:
            ordered.append(by_code[code])
    return ordered


async def get_best_tryon_image(db: AsyncSession, sku_id: str) -> TryonImageRef | None:
    candidates = await collect_tryon_candidates(db, sku_id)
    if not candidates:
        return None
    model_shots = [c for c in candidates if c.is_model_shot]
    return model_shots[0] if model_shots else candidates[0]


async def get_tryon_gallery(db: AsyncSession, sku_id: str) -> list[TryonImageRef]:
    candidates = await collect_tryon_candidates(db, sku_id)
    model_shots = [c for c in candidates if c.is_model_shot]
    return model_shots or candidates[:1]


def build_tryon_metadata(sku_id: str, name: str, body: dict, refs: list[TryonImageRef]) -> dict:
    primary = refs[0]
    gallery = [u for ref in refs if (u := ref.to_url())]
    return {
        "type": "tryon_result",
        "sku_id": sku_id,
        "sku_name": name,
        "image_url": primary.to_url(),
        "image_code": primary.image_code,
        "gallery_urls": gallery,
        "is_model_shot": primary.is_model_shot,
        "body": body,
        "actions": [
            {"type": "message", "label": "换一件看看", "text": "店里还有什么推荐？"},
        ],
    }
