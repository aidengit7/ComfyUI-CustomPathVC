# ComfyUI Video Combine (Custom Path)

A ComfyUI custom node that combines image sequences into video files, GIFs, or WebP animations — identical in spirit to **VHS Video Combine** from [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite), with one key addition: a **save_location** input that lets you write the output to any folder on your system.

## Features

- Output formats: **H.264 MP4**, **H.265 MP4**, **GIF**, **animated WebP**
- **Custom save location** — type any absolute path; the folder is created automatically if it does not exist
- Falls back to ComfyUI's output directory when no custom path is provided
- Pingpong / boomerang mode (forward → backward loop)
- Loop count control for GIF and WebP
- Live progress bar during encoding
- Auto-incrementing filenames so existing files are never overwritten

## Installation

1. Clone this repository into your `ComfyUI/custom_nodes/` folder:

   ```bash
   cd ComfyUI/custom_nodes
   git clone https://github.com/<your-username>/ComfyUI-VideoCombineCustomPath.git
   ```

2. Restart ComfyUI.

> **FFmpeg required** for MP4 output. FFmpeg is reused from [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite) if it is installed, otherwise it must be available in your system PATH.

## Node Inputs

| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `images` | IMAGE | — | Sequence of frames to encode |
| `frame_rate` | INT | 8 | Frames per second |
| `loop_count` | INT | 0 | Number of loops (0 = infinite, GIF/WebP only) |
| `filename_prefix` | STRING | `VideoOutput` | Base name for the output file |
| `format` | COMBO | `video/h264-mp4` | Output format |
| `pingpong` | BOOLEAN | False | Append frames in reverse for a boomerang effect |
| `save_output` | BOOLEAN | True | Save to output folder vs. temp folder (ignored when `save_location` is set) |
| `save_location` | STRING | *(blank)* | Absolute path to save folder — leave blank to use ComfyUI's output directory |

## Node Output

| Output | Type | Description |
|--------|------|-------------|
| `filepath` | STRING | Full path of the saved file |

## Supported Formats

| Format key | Extension | Encoder |
|---|---|---|
| `video/h264-mp4` | `.mp4` | FFmpeg libx264 |
| `video/h265-mp4` | `.mp4` | FFmpeg libx265 |
| `image/gif` | `.gif` | Pillow |
| `image/webp` | `.webp` | Pillow (lossless) |

## License

MIT
