import json
from pathlib import Path

from fastapi import APIRouter

from app.core.success_response import success_response

metadata_router = APIRouter(prefix="/api/metadata", tags=["metadata"])

META_DIR = Path(__file__).resolve().parents[1] / "pipeline" / "metadata"


@metadata_router.get("")
async def get_metadata():
    data = {}
    for name in ("dropdowns", "platforms", "languages", "ethnicities"):
        p = META_DIR / f"{name}.json"
        if p.exists():
            data[name] = json.loads(p.read_text(encoding="utf-8"))
    return success_response(data=data)
