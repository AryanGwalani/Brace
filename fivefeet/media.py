"""Image and video helpers: crop a photo to FastPAN2's frame, pull frames from a clip."""
import base64
import subprocess
from pathlib import Path

from PIL import Image, ImageOps

FRAME_W, FRAME_H = 1248, 704


def prepare_start(src, dst):
    """Cover-resize and centre-crop a photo to 1248x704 so framing is ours, not the API's."""
    image = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    image = ImageOps.fit(image, (FRAME_W, FRAME_H), method=Image.LANCZOS, centering=(0.5, 0.5))
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    image.save(dst, "PNG")
    return dst


def duration(mp4):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(mp4)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def frame_at(mp4, seconds, dst, width=832):
    """Save one frame at a timestamp as a JPEG."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{seconds:.3f}", "-i", str(mp4),
         "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(dst)],
        check=True,
    )
    return dst


def first_frame_png(mp4, dst):
    """Save the opening frame at full size, to use as a starting image."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-frames:v", "1", str(dst)], check=True
    )
    return dst


def sample_frames(mp4, out_dir, count=8):
    """Evenly spaced frames across the clip, ending near the last frame.
    Returns [(seconds, path), ...]."""
    total = duration(mp4)
    out_dir = Path(out_dir)
    frames = []
    for i in range(count):
        t = min(total * i / (count - 1), max(total - 0.05, 0))
        frames.append((round(t, 1), frame_at(mp4, t, out_dir / f"f{i:02d}.jpg")))
    return frames


def side_by_side(left_mp4, right_mp4, dst):
    """Before and after in one clip, for the demo video and the social post."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(left_mp4), "-i", str(right_mp4),
         "-filter_complex", "[0:v]scale=960:-2[a];[1:v]scale=960:-2[b];[a][b]hstack=inputs=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(dst)],
        check=True,
    )
    return dst


def b64(path):
    return base64.standard_b64encode(Path(path).read_bytes()).decode("utf-8")


def media_type(path):
    return "image/png" if str(path).lower().endswith(".png") else "image/jpeg"
