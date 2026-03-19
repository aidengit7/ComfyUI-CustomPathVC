import os
import subprocess
import numpy as np
import shutil
import folder_paths
import torch
from PIL import Image

try:
    from comfy.utils import ProgressBar
    HAS_PROGRESS = True
except ImportError:
    HAS_PROGRESS = False

import sys
print(f"[CustomPathVC] Using Python: {sys.executable}")


# ---------------------------------------------------------------------------
# FFmpeg discovery
# ---------------------------------------------------------------------------

def _find_ffmpeg():
    """
    Locate ffmpeg using (in order of preference):
      1. imageio-ffmpeg bundled binary  (installed via requirements.txt)
      2. ComfyUI-VideoHelperSuite bundled binary
      3. System PATH
    Returns None if ffmpeg cannot be found anywhere.
    """
    try:
        import imageio_ffmpeg
        path = imageio_ffmpeg.get_ffmpeg_exe()
        if path and os.path.isfile(path):
            return path
    except Exception:
        pass

    try:
        from videohelpersuite.utils import ffmpeg_path as vhs_ffmpeg
        if vhs_ffmpeg and os.path.isfile(vhs_ffmpeg):
            return vhs_ffmpeg
    except Exception:
        pass

    found = shutil.which("ffmpeg")
    return found if found else None


FFMPEG_PATH = _find_ffmpeg()
print(f"[CustomPathVC] FFmpeg path: {FFMPEG_PATH}")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tensor_to_uint8(tensor):
    """Convert IMAGE tensor (H, W, C) float32 [0,1] → uint8 ndarray."""
    return (tensor.cpu().numpy() * 255).clip(0, 255).astype(np.uint8)


def _to_pingpong(frames):
    """Yield frames forward then backward (minus duplicate endpoints)."""
    yield from frames
    for i in range(len(frames) - 2, 0, -1):
        yield frames[i]


def _unique_filepath(directory, prefix, extension):
    """Return (filename, full_path) that does not yet exist on disk."""
    counter = 1
    while True:
        name = f"{prefix}_{counter:05d}{extension}"
        full = os.path.join(directory, name)
        if not os.path.exists(full):
            return name, full
        counter += 1


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------

class VideoCombineCustomPath:
    """
    Combines a sequence of images into a video/GIF/WebP animation.

    Identical to VHS Video Combine but adds a *save_location* input so you
    can write the output to any folder on your system instead of being
    limited to ComfyUI's output directory.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "frame_rate": (
                    "INT",
                    {"default": 8, "min": 1, "max": 360, "step": 1},
                ),
                "loop_count": (
                    "INT",
                    {"default": 0, "min": 0, "max": 100, "step": 1,
                     "tooltip": "0 = loop forever (GIF/WebP only)"},
                ),
                "filename_prefix": ("STRING", {"default": "VideoOutput"}),
                "format": (["video/h264-mp4", "video/h265-mp4", "image/gif", "image/webp"],),
                "pingpong": (
                    "BOOLEAN",
                    {"default": False,
                     "tooltip": "Append frames in reverse to create a boomerang effect"},
                ),
                "save_output": (
                    "BOOLEAN",
                    {"default": True,
                     "tooltip": "Save to output folder (or temp if False). Ignored when save_location is set."},
                ),
                "save_location": (
                    "STRING",
                    {"default": "",
                     "placeholder": "Absolute path — leave blank to use ComfyUI output folder"},
                ),
            },
            "hidden": {
                "prompt": "PROMPT",
                "extra_pnginfo": "EXTRA_PNGINFO",
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("filepath",)
    OUTPUT_NODE = True
    CATEGORY = "Video/Custom"
    FUNCTION = "combine_video"

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def combine_video(
        self,
        images,
        frame_rate,
        loop_count,
        filename_prefix,
        format,
        pingpong,
        save_output,
        save_location,
        prompt=None,
        extra_pnginfo=None,
    ):
        # ── 1. Resolve output directory ──────────────────────────────────
        custom_path = save_location.strip() if save_location else ""
        if custom_path:
            output_dir = custom_path
            os.makedirs(output_dir, exist_ok=True)
        elif save_output:
            output_dir = folder_paths.get_output_directory()
        else:
            output_dir = folder_paths.get_temp_directory()

        # ── 2. Collect frames ────────────────────────────────────────────
        frames = list(images)  # list of (H,W,C) tensors
        if not frames:
            return {"ui": {"gifs": []}, "result": ("",)}

        if pingpong:
            frames = list(_to_pingpong(frames))

        # ── 3. Build output path ─────────────────────────────────────────
        ext_map = {
            "image/gif":     ".gif",
            "image/webp":    ".webp",
            "video/h264-mp4": ".mp4",
            "video/h265-mp4": ".mp4",
        }
        ext = ext_map.get(format, ".mp4")
        filename, output_path = _unique_filepath(output_dir, filename_prefix, ext)

        # ── 4. Encode ────────────────────────────────────────────────────
        pbar = ProgressBar(len(frames)) if HAS_PROGRESS else None

        if format in ("image/gif", "image/webp"):
            self._save_pillow(frames, output_path, format, frame_rate, loop_count, pbar)
        else:
            codec = "libx264" if format == "video/h264-mp4" else "libx265"
            self._save_ffmpeg(frames, output_path, frame_rate, codec, pbar)

        # ── 5. Build UI result ───────────────────────────────────────────
        # "gifs" key is recognised by the VHS frontend widget for previews.
        result_entry = {
            "filename": filename,
            "subfolder": "",
            "type": "output" if (save_output or custom_path) else "temp",
            "format": format,
        }
        return {
            "ui": {"gifs": [result_entry], "saved_path": output_path},
            "result": (output_path,),
        }

    # ------------------------------------------------------------------
    # Pillow encoder  (GIF / WebP)
    # ------------------------------------------------------------------

    def _save_pillow(self, frames, output_path, format, frame_rate, loop_count, pbar):
        pil_frames = []
        for frame in frames:
            pil_frames.append(Image.fromarray(_tensor_to_uint8(frame)))
            if pbar:
                pbar.update(1)

        duration_ms = max(1, int(1000 / frame_rate))
        pil_format = "GIF" if format == "image/gif" else "WEBP"

        save_kwargs = dict(
            format=pil_format,
            save_all=True,
            append_images=pil_frames[1:],
            duration=duration_ms,
            loop=loop_count,
        )
        if pil_format == "WEBP":
            save_kwargs["lossless"] = True

        pil_frames[0].save(output_path, **save_kwargs)

    # ------------------------------------------------------------------
    # FFmpeg encoder  (MP4 h264 / h265)
    # ------------------------------------------------------------------

    def _save_ffmpeg(self, frames, output_path, frame_rate, codec, pbar):
        if FFMPEG_PATH is None:
            raise RuntimeError(
                "FFmpeg was not found.\n\n"
                "To fix this, either:\n"
                "  1. Reinstall this node via ComfyUI Manager so that 'imageio-ffmpeg' is installed automatically.\n"
                "  2. Or install FFmpeg manually and make sure it is in your system PATH.\n\n"
                "Alternatively, switch the 'format' input to 'image/gif' or 'image/webp' which do not require FFmpeg."
            )

        first = _tensor_to_uint8(frames[0])
        h, w = first.shape[:2]
        # Codecs require even dimensions
        w -= w % 2
        h -= h % 2

        cmd = [
            FFMPEG_PATH,
            "-y",                          # overwrite without asking
            "-f",       "rawvideo",
            "-vcodec",  "rawvideo",
            "-s",       f"{w}x{h}",
            "-pix_fmt", "rgb24",
            "-r",       str(frame_rate),
            "-i",       "pipe:0",
            "-vcodec",  codec,
            "-pix_fmt", "yuv420p",
            "-crf",     "18",
            "-preset",  "slow",
            output_path,
        ]

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            for frame in frames:
                arr = _tensor_to_uint8(frame)[:h, :w, :]
                proc.stdin.write(arr.tobytes())
                if pbar:
                    pbar.update(1)
            proc.stdin.flush()
            proc.stdin.close()
            stderr_output = proc.stderr.read()
            if proc.wait() != 0:
                raise RuntimeError(
                    f"FFmpeg encoding failed.\n\nCommand: {' '.join(cmd)}\n\n"
                    f"stderr:\n{stderr_output.decode(errors='replace')}"
                )
        except Exception:
            proc.kill()
            raise


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

NODE_CLASS_MAPPINGS = {
    "VideoCombineCustomPath": VideoCombineCustomPath,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "VideoCombineCustomPath": "Video Combine (Custom Path) 🎥",
}
