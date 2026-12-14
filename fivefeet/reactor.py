"""Thin client for FastPAN2 on Reactor's Generations API.

One clip per request: upload an optional starting image, submit, poll, download.
Follows https://docs.reactor.inc/preview/fast-pan2-8q4x2m/tutorial
"""
import json
import mimetypes
import time
from pathlib import Path

import requests

from .config import require

BASE = "https://api.reactor.inc"
MODEL = "reactor/fast-pan2"


def _headers():
    return {"Authorization": f"Bearer {require('REACTOR_API_KEY')}"}


def upload(path):
    """Upload a still image and return its file_id (valid for about 24 hours)."""
    path = Path(path)
    data = path.read_bytes()
    mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
    created = requests.post(
        f"{BASE}/files",
        headers=_headers(),
        json={"name": path.name, "size": len(data), "mime_type": mime_type},
        timeout=30,
    )
    if not created.ok:
        raise RuntimeError(f"Upload create {created.status_code}: {created.text}")
    file = created.json()
    # The signed URL takes the bytes without the API key.
    put = requests.put(
        file["presigned_url"], headers={"Content-Type": mime_type}, data=data, timeout=120
    )
    put.raise_for_status()
    return file["file_id"]


def submit(prompt, seconds=5, seed=1000, starting_frame=None, prompt_mode="rewrite"):
    """Start one generation. Retries only on 429/503, where no generation was started."""
    body = {
        "model": MODEL,
        "input": {
            "prompt": prompt,
            "seconds": int(seconds),
            "seed": int(seed),
            "prompt_mode": prompt_mode,
        },
    }
    if starting_frame:
        body["input"]["starting_frame"] = starting_frame
    for attempt in range(8):
        created = requests.post(f"{BASE}/generations", headers=_headers(), json=body, timeout=60)
        if created.status_code in (429, 503):
            time.sleep(float(created.headers.get("Retry-After", 10)))
            continue
        if not created.ok:
            raise RuntimeError(f"Create {created.status_code}: {created.text}")
        return created.json()
    raise RuntimeError("Reactor had no capacity after several retries")


def wait_for(generation, on_status=None):
    """Poll until the generation succeeds or fails."""
    retry_after = 5.0
    last = generation["status"]
    while generation["status"] in ("queued", "running"):
        time.sleep(retry_after)
        response = requests.get(
            f"{BASE}/generations/{generation['id']}", headers=_headers(), timeout=30
        )
        retry_after = min(float(response.headers.get("Retry-After", 5)), 15.0)
        if response.status_code in (429, 503):
            continue  # a failed poll, not a failed generation
        response.raise_for_status()
        generation = response.json()
        if on_status and generation["status"] != last:
            on_status(generation["status"])
            last = generation["status"]
    if generation["status"] != "succeeded":
        raise RuntimeError(f"Generation {generation['id']} failed: {generation.get('error')}")
    return generation


def download(generation, folder):
    """Save output.mp4, last_frame.png and result.json into folder."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for file in generation["files"]:
        response = requests.get(file["url"], timeout=180)
        response.raise_for_status()
        (folder / file["name"]).write_bytes(response.content)
    return folder


def read_clip(folder):
    """Return the clip record from result.json, including the caption the model used."""
    result = json.loads((Path(folder) / "result.json").read_text())
    message = next(m for m in result["messages"] if m["type"] == "clip_generated")
    return message["data"]["clip"]


def generate(prompt, folder, seconds=5, seed=1000, starting_frame=None, prompt_mode="rewrite"):
    """Submit, wait, download. Returns a record with ids, timing and the caption."""
    started = time.time()
    generation = submit(prompt, seconds, seed, starting_frame, prompt_mode)
    generation = wait_for(generation)
    download(generation, folder)
    clip = read_clip(folder)
    return {
        "generation_id": generation["id"],
        "folder": str(folder),
        "prompt": prompt,
        "seconds": int(seconds),
        "seed": int(seed),
        "prompt_mode": prompt_mode,
        "caption": clip.get("caption"),
        "rewrite_status": clip.get("rewrite_status"),
        "rewrite_reason": clip.get("rewrite_reason"),
        "wall_seconds": round(time.time() - started, 1),
    }
