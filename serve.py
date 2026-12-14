#!/usr/bin/env python
"""Local server for the Ten Seconds app.

Serves the page and its videos (with byte-range support, so clips can be scrubbed),
accepts a room photo, and starts the simulation pipeline on it.

  python serve.py            # then open http://localhost:8765

It listens on this machine only. An uploaded photo is re-saved without its metadata,
kept in photos/uploads/, and sent to the video model and the vision model.
"""
import io
import json
import os
import re
import subprocess
import sys
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT / "photos" / "uploads"
RESULTS = ROOT / "results"
MAX_UPLOAD = 15 * 1024 * 1024
NAME = re.compile(r"^[a-z0-9-]{1,60}$")
JOBS = {}  # run name -> subprocess.Popen


def running():
    return [name for name, job in JOBS.items() if job.poll() is None]


def start_job(image_bytes):
    """Check the upload really is a picture, save a clean copy, and start the pipeline."""
    from PIL import Image, ImageOps

    try:
        Image.open(io.BytesIO(image_bytes)).verify()
        picture = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    except Exception:
        raise ValueError("That file is not a photo we can read. Use a JPEG or PNG.")
    if min(picture.size) < 400:
        raise ValueError("That photo is too small. Use one at least 400 pixels on its short side.")
    name = "room-" + time.strftime("%H%M%S")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    photo = UPLOADS / f"{name}.jpg"
    picture.save(photo, "JPEG", quality=92)  # re-encoding drops location and camera metadata
    run_dir = RESULTS / name
    run_dir.mkdir(parents=True, exist_ok=True)
    log = open(run_dir / "log.txt", "w")
    JOBS[name] = subprocess.Popen(
        [sys.executable, str(ROOT / "run.py"), "full", "--mode", "quake", "--photo", str(photo),
         "--name", name, "--title", "Your room, " + time.strftime("%H:%M"),
         "--source-note", "a photo uploaded to this app"],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    return name


def job_status(name):
    """Where a run has got to, read from its log, in terms the progress screen can show."""
    job = JOBS.get(name)
    log_path = RESULTS / name / "log.txt"
    lines = log_path.read_text(errors="replace").strip().splitlines() if log_path.exists() else []
    step = 1
    for line in lines:
        if "futures on the home as it is" in line:
            step = 2
        elif "simulating the fix" in line:
            step = 3
        elif "futures on the fixed home" in line:
            step = 4
    side = "before seed" if step == 2 else "after seed"
    ready = sum(1 for line in lines if side in line and "clip ready" in line)
    finished = any("saved results/" in line for line in lines)
    if job is not None and job.poll() is None:
        state = "running"
    elif finished or (job is not None and job.returncode == 0):
        state = "done"
    elif job is not None:
        state = "failed"
    else:
        state = "unknown"  # the app was restarted while this run was going
    error = ""
    if state == "failed":
        unusable = [line.split("Photo not usable:", 1)[1].strip() for line in lines if "Photo not usable:" in line]
        text = "\n".join(lines)
        if unusable:
            error = "We could not use this photo. " + unusable[0]
        elif "credit balance is too low" in text:
            error = ("The Claude account behind this app has run out of credit, so the photo could not be read. "
                     "Add credit in the Anthropic Console, then try again.")
        elif "authentication" in text.lower() or "invalid x-api-key" in text.lower() or "401" in text:
            error = "One of the app's API keys was not accepted. Check the keys in the .env file."
        else:
            error = "The simulation stopped before it finished."
    elapsed = int(time.time() - log_path.stat().st_birthtime) if log_path.exists() else 0
    return {"name": name, "state": state, "step": step, "ready": ready, "elapsed": elapsed, "error": error[:400],
            "attempts": sum(1 for line in lines if "simulating the fix" in line),
            "partial": (RESULTS / name / "run.json").exists()}


class Handler(SimpleHTTPRequestHandler):
    def send_json(self, payload, code=200):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if urlparse(self.path).path != "/api/upload":
            return self.send_json({"error": "Not found."}, 404)
        # Only this page may start a run: a form on another website cannot set this header.
        if self.headers.get("X-Ten-Seconds") != "upload":
            return self.send_json({"error": "Not allowed."}, 403)
        if running():
            return self.send_json({"error": "A room is already being simulated. Wait for it to finish.",
                                   "name": running()[0]}, 409)
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_UPLOAD:
            return self.send_json({"error": "The photo must be smaller than 15 MB."}, 413)
        try:
            name = start_job(self.rfile.read(size))
        except ValueError as error:
            return self.send_json({"error": str(error)}, 400)
        self.send_json({"name": name})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/ping":
            return self.send_json({"upload": True, "running": running()})
        if url.path == "/api/status":
            name = (parse_qs(url.query).get("name") or [""])[0]
            if not NAME.match(name):
                return self.send_json({"error": "Bad name."}, 400)
            return self.send_json(job_status(name))
        return super().do_GET()

    def send_head(self):
        path = self.translate_path(self.path)
        # Never serve the key file, the virtual environment or the archive.
        blocked = (".env", ".venv", ".git", "archive")
        try:
            parts = Path(path).relative_to(ROOT).parts
        except ValueError:
            self.send_error(404)
            return None
        if any(part.startswith(blocked) for part in parts):
            self.send_error(404)
            return None
        range_header = self.headers.get("Range")
        if not range_header or not os.path.isfile(path):
            return super().send_head()
        match = re.match(r"bytes=(\d*)-(\d*)", range_header)
        size = os.path.getsize(path)
        start = int(match.group(1)) if match and match.group(1) else 0
        end = int(match.group(2)) if match and match.group(2) else size - 1
        end = min(end, size - 1)
        if start > end:
            self.send_error(416)
            return None
        handle = open(path, "rb")
        handle.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._remaining = end - start + 1
        return handle

    def copyfile(self, source, outputfile):
        remaining = getattr(self, "_remaining", None)
        if remaining is None:
            return super().copyfile(source, outputfile)
        while remaining > 0:
            chunk = source.read(min(64 * 1024, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)
        self._remaining = None

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(ROOT)))
    print(f"Ten Seconds: http://localhost:{port}", flush=True)
    server.serve_forever()
