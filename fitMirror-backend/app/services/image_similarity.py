"""感知哈希 (dHash) 图片相似度检索，用于客服发图匹配店铺 SKU。"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image


def compute_dhash(image_bytes: bytes | None = None, path: str | Path | None = None, size: int = 8) -> str:
    if image_bytes:
        img = Image.open(io.BytesIO(image_bytes))
    elif path and Path(path).exists():
        img = Image.open(path)
    else:
        raise ValueError("需要提供 image_bytes 或有效 path")
    img = img.convert("L").resize((size + 1, size))
    px = list(img.getdata())
    bits = []
    for y in range(size):
        for x in range(size):
            bits.append(px[y * (size + 1) + x] > px[y * (size + 1) + x + 1])
    return "".join("1" if b else "0" for b in bits)


def hamming_distance(a: str, b: str) -> int:
    if not a or not b or len(a) != len(b):
        return 999
    return sum(c1 != c2 for c1, c2 in zip(a, b))


def find_best_match(
    query_hash: str,
    candidates: list[dict],
    *,
    max_distance: int = 12,
) -> dict | None:
    """在 candidates（即 catalog hash_index）中找与用户图最接近的 SKU。

    max_distance：汉明距离阈值，超过则视为无匹配（默认 12，64 位哈希约允许 18% 位不同）
    返回 dict 含 id、image_hash、distance 等，distance 越小两张图越像。
    """
    ranked = find_top_matches(query_hash, candidates, top_k=1, max_distance=max_distance)
    return ranked[0] if ranked else None


def find_top_matches(
    query_hash: str,
    candidates: list[dict],
    *,
    top_k: int = 3,
    max_distance: int | None = None,
) -> list[dict]:
    """按汉明距离升序返回最相似的候选 SKU。"""
    scored: list[dict] = []
    for c in candidates:
        h = c.get("image_hash") or ""
        if not h:
            continue
        d = hamming_distance(query_hash, h)
        if max_distance is not None and d > max_distance:
            continue
        # distance：两张图 dHash 的汉明距离，0=完全相同，越大差异越大
        scored.append({**c, "distance": d})
    scored.sort(key=lambda x: x["distance"])
    return scored[:top_k]
