"""Worker de miniaturas con lazy polling.

Uso:
  python -m worker.capture            # una pasada
  python -m worker.capture --loop     # en bucle cada WORKER_INTERVAL segundos
  python -m worker.capture --all      # ignora regiones activas (precarga inicial; úsalo con cuidado)
"""
import argparse
import asyncio
import io
import time
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from app import config, db

MAX_BYTES = 8 * 1024 * 1024


def make_thumb(data: bytes, size=config.THUMB_SIZE) -> bytes:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "WEBP", quality=72, method=4)
    return out.getvalue()


class LocalStore:
    def __init__(self, root=config.THUMBS_DIR, base_url=config.THUMBS_BASE_URL):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")

    def put(self, key: str, data: bytes) -> str:
        (self.root / key).write_bytes(data)
        return f"{self.base_url}/{key}?v={int(time.time())}"


class R2Store:
    def __init__(self):
        import boto3

        self.s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{config.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            aws_access_key_id=config.R2_ACCESS_KEY_ID,
            aws_secret_access_key=config.R2_SECRET_ACCESS_KEY,
            region_name="auto",
        )
        self.base_url = config.THUMBS_BASE_URL.rstrip("/")

    def put(self, key: str, data: bytes) -> str:
        self.s3.put_object(Bucket=config.R2_BUCKET, Key=key, Body=data, ContentType="image/webp",
                           CacheControl="public, max-age=300")
        return f"{self.base_url}/{key}?v={int(time.time())}"


def get_store():
    return R2Store() if config.THUMBS_BACKEND == "r2" else LocalStore()


def thumb_key(cam_id: str) -> str:
    return cam_id.replace(":", "_").replace("/", "_") + ".webp"


async def fetch_image(client: httpx.AsyncClient, url: str) -> bytes:
    async with client.stream("GET", url) as r:
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if ctype and not ctype.startswith("image/"):
            raise ValueError(f"content-type no es imagen: {ctype}")
        buf = bytearray()
        async for chunk in r.aiter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ValueError("imagen demasiado grande")
        return bytes(buf)


async def process(rows, store, conn, fetcher=fetch_image) -> tuple[int, int]:
    sem = asyncio.Semaphore(config.WORKER_CONCURRENCY)
    ok = fail = 0
    async with httpx.AsyncClient(timeout=10, follow_redirects=True,
                                 headers={"User-Agent": config.USER_AGENT}) as client:
        async def one(r):
            nonlocal ok, fail
            # Solo URLs del catálogo y http(s): evita SSRF
            if not r["image_url"] or not r["image_url"].startswith(("http://", "https://")):
                return
            async with sem:
                try:
                    data = await fetcher(client, r["image_url"])
                    thumb = await asyncio.to_thread(make_thumb, data)
                    url = await asyncio.to_thread(store.put, thumb_key(r["id"]), thumb)
                    db.set_thumb(conn, r["id"], url)
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    db.mark_failed(conn, r["id"])
                    fail += 1
                    print(f"  ✗ {r['id']}: {e}")

        await asyncio.gather(*(one(r) for r in rows))
    return ok, fail


def run_once(all_cams: bool = False) -> None:
    conn = db.connect()
    if all_cams:
        rows = conn.execute("SELECT * FROM cameras WHERE rehost=1").fetchall()
    else:
        rows = db.cameras_due_for_refresh(conn)
    if not rows:
        print("Nada que actualizar (sin regiones activas o miniaturas al día)")
        return
    ok, fail = asyncio.run(process(rows, get_store(), conn))
    print(f"Miniaturas: {ok} ok, {fail} fallos")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--loop", action="store_true")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    while True:
        run_once(a.all)
        if not a.loop:
            break
        time.sleep(config.WORKER_INTERVAL)


if __name__ == "__main__":
    main()
