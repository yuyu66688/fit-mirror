from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import rate_limit
from app.core.success_response import success_response
from app.db.db_config import get_db
from app.models.sku import SkuArtifact
from app.services import sku_service

sku_router = APIRouter(prefix="/api/sku", tags=["sku"])


@sku_router.get("")
async def list_skus(page: int = 1, size: int = 200, db: AsyncSession = Depends(get_db)):
    size = min(max(1, size), 500)
    items, total = await sku_service.list_skus(db, page, size)
    data = []
    for sku in items:
        arts = (
            await db.execute(select(SkuArtifact).where(SkuArtifact.sku_id == sku.id))
        ).scalars().all()
        data.append(await sku_service.sku_to_dict(sku, list(arts)))
    return success_response(data={"items": data, "total": total})


@sku_router.get("/{sku_id}/workspace")
async def get_sku_workspace(sku_id: str, db: AsyncSession = Depends(get_db)):
    from app.services.workspace_service import get_workspace_bundle

    sku = await sku_service.get_sku(db, sku_id)
    if not sku:
        return success_response(message="SKU not found", data=None)
    data = await get_workspace_bundle(db, sku_id)
    return success_response(data=data)


@sku_router.get("/{sku_id}/tryon-image")
async def get_sku_tryon_image(sku_id: str, code: str | None = None, db: AsyncSession = Depends(get_db)):
    from fastapi.responses import FileResponse

    from app.services.tryon_image_service import collect_tryon_candidates, get_best_tryon_image
    from app.utils.path_tool import resolve_storage_path

    if code:
        candidates = await collect_tryon_candidates(db, sku_id)
        ref = next((c for c in candidates if c.image_code == code), None)
    else:
        ref = await get_best_tryon_image(db, sku_id)

    if not ref:
        return success_response(message="not found", data=None)

    path = resolve_storage_path(ref.file_path)
    if not path or not path.exists():
        return success_response(message="not found", data=None)
    return FileResponse(path)


@sku_router.get("/{sku_id}/image")
async def get_sku_image(sku_id: str, db: AsyncSession = Depends(get_db)):
    from pathlib import Path

    from fastapi.responses import FileResponse

    sku = await sku_service.get_sku(db, sku_id)
    if not sku or not sku.source_image_path:
        return success_response(message="not found", data=None)
    from app.utils.path_tool import resolve_storage_path

    path = resolve_storage_path(sku.source_image_path)
    if not path or not path.exists():
        return success_response(message="not found", data=None)
    return FileResponse(path)


@sku_router.get("/{sku_id}")
async def get_sku(sku_id: str, db: AsyncSession = Depends(get_db)):
    sku = await sku_service.get_sku(db, sku_id)
    if not sku:
        return success_response(message="SKU not found", data=None)
    arts = (await db.execute(select(SkuArtifact).where(SkuArtifact.sku_id == sku_id))).scalars().all()
    return success_response(data=await sku_service.sku_to_dict(sku, list(arts)))


@sku_router.post("")
async def create_sku(
    sku_code: str = Form(...),
    name: str = Form(""),
    category: str = Form(""),
    style: str = Form(""),
    platform: str = Form("淘宝"),
    language: str = Form("中文"),
    model_attrs: str = Form(""),
    model_scene: str = Form("居家"),
    shooting_style: str = Form("棚拍"),
    face_visible: str = Form("show"),
    additional_requirements: str = Form(""),
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read() if image else None
    sku = await sku_service.create_sku(
        db,
        sku_code=sku_code,
        name=name,
        category=category,
        style=style,
        platform=platform,
        language=language,
        model_attrs=model_attrs,
        model_scene=model_scene,
        shooting_style=shooting_style,
        face_visible=face_visible,
        additional_requirements=additional_requirements,
        image_bytes=image_bytes,
        image_filename=image.filename if image else "original.png",
    )
    return success_response(data={"id": sku.id, "sku_code": sku.sku_code})


@sku_router.put("/{sku_id}")
async def update_sku(
    sku_id: str,
    sku_code: str = Form(""),
    name: str = Form(""),
    category: str = Form(""),
    style: str = Form(""),
    platform: str = Form(""),
    language: str = Form(""),
    model_attrs: str = Form(""),
    model_scene: str = Form(""),
    shooting_style: str = Form(""),
    face_visible: str = Form(""),
    additional_requirements: str = Form(""),
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    _: None = rate_limit(10, 60),
):
    image_bytes = await image.read() if image else None
    sku = await sku_service.update_sku(
        db,
        sku_id,
        sku_code=sku_code or None,
        name=name or None,
        category=category or None,
        style=style or None,
        platform=platform or None,
        language=language or None,
        model_attrs=model_attrs or None,
        model_scene=model_scene or None,
        shooting_style=shooting_style or None,
        face_visible=face_visible or None,
        additional_requirements=additional_requirements or None,
        image_bytes=image_bytes,
        image_filename=image.filename if image else "original.png",
    )
    if not sku:
        return success_response(message="SKU not found", data=None)
    return success_response(data={"id": sku.id, "sku_code": sku.sku_code})
