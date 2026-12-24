"""
file_processor.py — ROSE Universal File Processor

Supported types:
  image   → describe, ocr, resize, convert, compress, crop
  pdf     → summarize, extract_text, extract_pages, to_word
  docx    → summarize, extract_text, reformat, translate_hint
  txt/md  → summarize, reformat, translate_hint, word_count
  csv     → analyze, filter, sort, convert, stats
  xlsx    → analyze, filter, convert, stats
  json    → validate, format, extract, convert
  code    → explain, review, fix, run, document
  audio   → transcribe, trim, convert, info
  video   → trim, extract_audio, extract_frame, info, compress
  zip     → list, extract
  pptx    → summarize, extract_text, to_pdf
"""

import re
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from core.ai import get_text_model as _gemini_client


def _detect_type(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    image_exts = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tiff", "svg", "ico"}
    video_exts = {"mp4", "avi", "mov", "mkv", "wmv", "flv", "webm", "m4v", "3gp"}
    audio_exts = {"mp3", "wav", "ogg", "m4a", "aac", "flac", "wma", "opus"}
    code_exts  = {"py", "js", "ts", "jsx", "tsx", "html", "css", "java", "c",
                  "cpp", "cs", "go", "rs", "rb", "php", "swift", "kt", "sh",
                  "bash", "ps1", "lua", "r", "m", "sql", "yaml", "toml"}
    archive_exts = {"zip", "rar", "tar", "gz", "7z", "bz2", "xz"}

    if ext in image_exts:  return "image"
    if ext in video_exts:  return "video"
    if ext in audio_exts:  return "audio"
    if ext in code_exts:   return "code"
    if ext in archive_exts: return "archive"
    if ext == "pdf":       return "pdf"
    if ext in ("docx", "doc"): return "docx"
    if ext in ("txt", "md", "rst", "log"): return "text"
    if ext in ("csv", "tsv"): return "csv"
    if ext in ("xlsx", "xls", "ods"): return "excel"
    if ext == "json":      return "json"
    if ext == "xml":       return "xml"
    if ext in ("pptx", "ppt"): return "pptx"
    return "unknown"


def _file_size_str(path: Path) -> str:
    size = path.stat().st_size
    if size < 1024:        return f"{size} B"
    if size < 1024**2:     return f"{size/1024:.1f} KB"
    if size < 1024**3:     return f"{size/1024**2:.1f} MB"
    return f"{size/1024**3:.1f} GB"

def _output_path(src: Path, suffix: str, new_ext: str = None) -> Path:
    """A new file next to the source. Existing files are never overwritten."""
    ext  = new_ext or src.suffix
    name = f"{src.stem}_{re.sub(r'[^\w.-]+', '_', suffix)[:40]}"
    out, n = src.parent / f"{name}{ext}", 2
    while out.exists():
        out, n = src.parent / f"{name} ({n}){ext}", n + 1
    return out


def _with_instruction(task: str, params: dict) -> str:
    """The task for the model, with the user's own words when there are any."""
    wish = str(params.get("instruction") or "").strip()
    return f"{task}\n\nThe user asked: {wish}" if wish else task


def _ffmpeg(args: list, out: Path, timeout: int = 300) -> None:
    """Run ffmpeg to create `out`. Raises RuntimeError with the reason when it fails."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg isn't installed. Get it from https://ffmpeg.org/download.html")
    try:
        done = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *map(str, args), str(out), "-y"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        problem = "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["ffmpeg failed"])[-1][:300]
    except subprocess.TimeoutExpired:
        problem = f"it took longer than {timeout // 60} minutes"
    if problem:
        out.unlink(missing_ok=True)   # a half-written file looks like a finished one
        raise RuntimeError(problem)


def _media_info(path: Path) -> dict:
    """ffprobe's description of an audio or video file, or {} without ffprobe."""
    try:
        done = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        return json.loads(done.stdout) if done.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def _length(info: dict) -> str:
    mins, secs = divmod(int(float(info.get("format", {}).get("duration") or 0)), 60)
    return f"{mins}m {secs}s"


def _trim_args(params: dict) -> list:
    end = str(params.get("end") or "")
    return ["-ss", str(params.get("start") or "0"), *(["-to", end] if end and end != "0" else [])]


def _process_image(path: Path, action: str, params: dict, speak=None) -> str:
    try:
        from PIL import Image
    except ImportError:
        return "Pillow is not installed. Run: pip install Pillow"

    action = action or "describe"

    if action in ("describe", "ocr", "analyze", "read", "extract_text"):
        try:
            model  = _gemini_client()
            img    = Image.open(path)
            prompt = {
                "describe": "Describe this image in detail.",
                "ocr":      "Extract all text visible in this image. Return only the text, formatted clearly.",
                "analyze":  "Analyze this image thoroughly: objects, colors, composition, any text, context.",
                "read":     "Read all text in this image, preserving structure and formatting.",
                "extract_text": "Extract all text from this image.",
            }.get(action, "Describe this image.")

            if params.get("instruction"):
                prompt = params["instruction"]

            response = model.generate_content([prompt, img])
            result   = response.text.strip()

            if len(result) > 500 and params.get("save", True):
                out = _output_path(path, "result", ".txt")
                out.write_text(result, encoding="utf-8")
                return f"{result[:300]}...\n\nFull result saved to: {out}"
            return result
        except Exception as e:
            return f"AI image analysis failed: {e}"

    if action == "resize":
        width  = int(params.get("width",  0))
        height = int(params.get("height", 0))
        scale  = float(params.get("scale", 0))
        try:
            img = Image.open(path)
            w, h = img.size
            if scale:
                new_size = (int(w * scale), int(h * scale))
            elif width and height:
                new_size = (width, height)
            elif width:
                new_size = (width, int(h * width / w))
            elif height:
                new_size = (int(w * height / h), height)
            else:
                return "Please specify width, height, or scale."
            out = _output_path(path, f"resized_{new_size[0]}x{new_size[1]}")
            img.resize(new_size, Image.LANCZOS).save(out)
            return f"Resized from {w}x{h} to {new_size[0]}x{new_size[1]}. Saved: {out.name}"
        except Exception as e:
            return f"Resize failed: {e}"

    if action == "convert":
        fmt = params.get("format", "png").lower().strip(".")
        fmt_map = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG",
                   "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF"}
        pil_fmt = fmt_map.get(fmt, fmt.upper())
        try:
            img = Image.open(path).convert("RGB") if fmt in ("jpg", "jpeg") else Image.open(path)
            out = _output_path(path, "converted", f".{fmt}")
            img.save(out, pil_fmt)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except Exception as e:
            return f"Convert failed: {e}"

    if action == "compress":
        quality = int(params.get("quality", 70))
        try:
            img = Image.open(path).convert("RGB")
            out = _output_path(path, f"compressed_q{quality}", ".jpg")
            img.save(out, "JPEG", quality=quality, optimize=True)
            before = _file_size_str(path)
            after  = _file_size_str(out)
            return f"Compressed: {before} → {after}. Saved: {out.name}"
        except Exception as e:
            return f"Compress failed: {e}"

    if action == "info":
        try:
            img = Image.open(path)
            return (f"Image info: {img.format}, {img.size[0]}x{img.size[1]}px, "
                    f"mode: {img.mode}, size: {_file_size_str(path)}")
        except Exception as e:
            return f"Info failed: {e}"

    return _process_image(path, "describe", {"instruction": f"{action}: {params}"})

def _process_pdf(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "summarize"

    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            return "This PDF needs a password."
        pages = len(reader.pages)
    except ImportError:
        return "pypdf is not installed. Run: python setup.py"
    except Exception as e:
        return f"Could not read this PDF: {e}"

    def _extract_pdf_text(max_chars=50000) -> str:
        text = ""
        for page in reader.pages:
            text += (page.extract_text() or "") + "\n"
            if len(text) > max_chars:
                break
        return text[:max_chars]

    if action not in ("summarize", "extract_text", "translate_hint", "analyze", "reformat", "info", "to_word"):
        params, action = {**params, "instruction": f"{action} {params.get('instruction') or ''}"}, "analyze"

    if action in ("summarize", "extract_text", "translate_hint", "analyze", "reformat"):
        text = _extract_pdf_text(5_000_000 if action == "extract_text" else 50_000)
        if not text.strip():
            return "Could not extract text from PDF (may be scanned/image-based)."

        if action == "extract_text":
            out = _output_path(path, "text", ".txt")
            out.write_text(text, encoding="utf-8")
            return f"Text extracted ({len(text)} chars). Saved: {out.name}"

        prompt_map = {
            "summarize":      f"Summarize this PDF document concisely:\n\n{text}",
            "analyze":        f"Analyze this document thoroughly:\n\n{text}",
            "translate_hint": f"What language is this document in and what does it say? Summarize:\n\n{text}",
            "reformat":       f"Reformat this text cleanly with proper structure:\n\n{text}",
        }
        try:
            model    = _gemini_client()
            response = model.generate_content(_with_instruction(prompt_map[action], params))
            result   = response.text.strip()
            if len(result) > 600 and params.get("save", True):
                out = _output_path(path, action, ".txt")
                out.write_text(result, encoding="utf-8")
                return f"{result[:400]}...\n\nFull result saved: {out.name}"
            return result
        except Exception as e:
            return f"AI analysis failed: {e}"

    if action == "info":
        return f"PDF: {pages} page{'' if pages == 1 else 's'}, size: {_file_size_str(path)}"

    if action == "to_word":
        text = _extract_pdf_text(5_000_000)
        if not text.strip():
            return "Could not extract text to convert."
        try:
            from docx import Document
            doc  = Document()
            doc.add_heading(path.stem, 0)
            for para in text.split("\n\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
            out = _output_path(path, "converted", ".docx")
            doc.save(out)
            return f"Converted to Word document. Saved: {out.name}"
        except ImportError:
            return "python-docx not installed. Run: pip install python-docx"
    return "Done."


def _process_text_doc(path: Path, file_type: str, action: str,
                       params: dict, speak=None) -> str:
    action = action or "summarize"

    def _read_content() -> str:
        if file_type == "docx":
            try:
                from docx import Document
                doc  = Document(path)
                return "\n".join(p.text for p in doc.paragraphs)
            except Exception as e:
                raise RuntimeError(f"could not open the Word document: {e}") from e
        else:
            return path.read_text(encoding="utf-8", errors="ignore")

    content = _read_content()
    if not content.strip():
        return "File appears to be empty."

    if action in ("word_count", "info"):
        words = len(content.split())
        chars = len(content)
        lines = len(content.splitlines())
        return f"Word count: {words} words, {chars} characters, {lines} lines."

    if action == "extract_text":
        if file_type != "txt":
            out = _output_path(path, "extracted", ".txt")
            out.write_text(content, encoding="utf-8")
            return f"Text extracted. Saved: {out.name}"
        return content[:2000]

    prompt_map  = {
        "summarize":  f"Summarize this document concisely:\n\n{content[:40000]}",
        "analyze":    f"Analyze this document:\n\n{content[:40000]}",
        "reformat":   f"Reformat this text with clean structure, proper headings and paragraphs:\n\n{content[:40000]}",
        "fix":        f"Fix grammar, spelling and style issues in this text:\n\n{content[:40000]}",
        "translate_hint": f"What language is this and what does it say? Summarize:\n\n{content[:10000]}",
        "to_bullet":  f"Convert this text into a clear bullet-point summary:\n\n{content[:40000]}",
    }
    prompt = prompt_map.get(action, f"Task: {action}\n\n{content[:40000]}")

    try:
        model    = _gemini_client()
        response = model.generate_content(_with_instruction(prompt, params))
        result   = response.text.strip()
        if len(result) > 600 and params.get("save", True):
            out = _output_path(path, action, ".txt")
            out.write_text(result, encoding="utf-8")
            return f"{result[:400]}...\n\nFull result saved: {out.name}"
        return result
    except Exception as e:
        return f"AI processing failed: {e}"


def _process_data(path: Path, file_type: str, action: str,
                  params: dict, speak=None) -> str:
    try:
        import pandas as pd
    except ImportError:
        return "pandas is not installed. Run: python setup.py"

    action = action or "analyze"

    try:
        if file_type == "csv":
            df = pd.read_csv(path, encoding="utf-8-sig", encoding_errors="replace",
                             sep="\t" if path.suffix.lower() == ".tsv" else ",")
        else:
            df = pd.read_excel(path)
    except Exception as e:
        return f"Could not read file: {e}"

    if action == "info":
        return (f"Rows: {len(df)}, Columns: {len(df.columns)}\n"
                f"Columns: {', '.join(map(str, df.columns))}\n"
                f"Size: {_file_size_str(path)}")

    if action == "stats":
        try:
            desc = df.describe(include="all").to_string()
            return f"Statistics:\n{desc[:2000]}"
        except Exception as e:
            return f"Stats failed: {e}"

    if action == "analyze":
        preview = df.head(50).to_string()
        prompt  = (f"Analyze this dataset. Columns: {list(df.columns)}\n"
                   f"Rows: {len(df)}\nPreview:\n{preview}\n\n"
                   f"Give insights, patterns, and notable findings.")
        try:
            model    = _gemini_client()
            response = model.generate_content(_with_instruction(prompt, params))
            return response.text.strip()
        except Exception as e:
            return f"AI analysis failed: {e}"

    if action in ("convert", "to_csv", "to_excel", "to_json"):
        fmt = {"to_csv": "csv", "to_excel": "xlsx", "to_json": "json",
               "convert": str(params.get("format") or "csv").lower().lstrip(".")}.get(action, "csv")
        try:
            if fmt == "csv":
                out = _output_path(path, "converted", ".csv")
                df.to_csv(out, index=False, encoding="utf-8")
            elif fmt == "xlsx":
                out = _output_path(path, "converted", ".xlsx")
                df.to_excel(out, index=False)
            elif fmt == "json":
                out = _output_path(path, "converted", ".json")
                df.to_json(out, orient="records", force_ascii=False, indent=2)
            else:
                return f"Can't convert a table to {fmt}. Use csv, xlsx or json."
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except Exception as e:
            return f"Convert failed: {e}"

    if action == "filter":
        col       = params.get("column", "")
        value     = params.get("value", "")
        condition = params.get("condition", "equals")
        if not col or col not in df.columns:
            return f"Column '{col}' not found. Available: {', '.join(map(str, df.columns))}"
        try:
            same = df[col].astype(str).str.strip().str.casefold() == str(value).strip().casefold()
            if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
                try:
                    same = df[col] == float(value)
                except ValueError:
                    pass   # text never equals a number
            if condition == "equals":     filtered = df[same]
            elif condition == "contains": filtered = df[df[col].astype(str).str.contains(str(value), case=False, regex=False)]
            elif condition == "gt":       filtered = df[df[col] > float(value)]
            elif condition == "lt":       filtered = df[df[col] < float(value)]
            else:
                return f"Unknown condition '{condition}'. Use equals, contains, gt or lt."
            out = _output_path(path, "filtered", ".csv")
            filtered.to_csv(out, index=False)
            return f"Filtered: {len(filtered)} {'row matches' if len(filtered) == 1 else 'rows match'}. Saved: {out.name}"
        except Exception as e:
            return f"Filter failed: {e}"

    if action == "sort":
        col = params.get("column") or df.columns[0]
        if col not in df.columns:
            return f"Column '{col}' not found. Available: {', '.join(map(str, df.columns))}"
        asc = str(params.get("ascending", True)).lower() not in ("false", "0", "no")
        try:
            sorted_df = df.sort_values(col, ascending=asc)
            out = _output_path(path, "sorted", ".csv" if file_type == "csv" else ".xlsx")
            sorted_df.to_csv(out, index=False) if file_type == "csv" else sorted_df.to_excel(out, index=False)
            return f"Sorted by '{col}'. Saved: {out.name}"
        except Exception as e:
            return f"Sort failed: {e}"

    preview = df.head(30).to_string()
    try:
        model    = _gemini_client()
        response = model.generate_content(
            _with_instruction(f"Task: {action}\nDataset ({len(df)} rows, cols: {list(df.columns)}):\n{preview}", params)
        )
        return response.text.strip()
    except Exception as e:
        return f"Processing failed: {e}"


def _process_json(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "analyze"
    try:
        content = path.read_text(encoding="utf-8")
        data    = json.loads(content)
    except Exception as e:
        return f"Invalid JSON: {e}"

    if action == "validate":
        return f"Valid JSON. Type: {type(data).__name__}, size: {_file_size_str(path)}"

    if action == "format":
        out = _output_path(path, "formatted", ".json")
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Formatted JSON saved: {out.name}"

    if action in ("analyze", "summarize", "extract"):
        preview = json.dumps(data, indent=2, ensure_ascii=False)[:8000]
        prompt  = f"Task: {action} this JSON data:\n{preview}"
        if params.get("instruction"):
            prompt = f"{params['instruction']}\n\nJSON data:\n{preview}"
        try:
            model    = _gemini_client()
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"AI processing failed: {e}"

    if action == "to_csv":
        try:
            import pandas as pd
            if isinstance(data, list):
                df  = pd.DataFrame(data)
                out = _output_path(path, "converted", ".csv")
                df.to_csv(out, index=False)
                return f"Converted to CSV. Saved: {out.name}"
            return "JSON must be an array of objects to convert to CSV."
        except ImportError:
            return "pandas is not installed. Run: python setup.py"

    return _process_json(path, "analyze", {"instruction": action})

def _process_xml(path: Path, action: str, params: dict, speak=None) -> str:
    if action in ("validate", "info"):
        import xml.etree.ElementTree as ET
        try:
            root = ET.parse(path).getroot()
            return f"Valid XML. Root: {root.tag}, {len(root)} items inside it, size: {_file_size_str(path)}"
        except ET.ParseError as e:
            return f"Invalid XML: {e}"
    return _process_text_doc(path, "xml", action or "analyze", params, speak)


def _process_code(path: Path, action: str, params: dict, speak=None) -> str:
    action  = action or "explain"
    content = path.read_text(encoding="utf-8", errors="ignore")
    ext     = path.suffix.lstrip(".")

    if action == "run":
        if ext == "py":
            try:
                result = subprocess.run(
                    [sys.executable, str(path)],
                    capture_output=True, text=True, timeout=30
                )
                out = result.stdout or result.stderr
                return f"Output:\n{out[:2000]}" if out else "No output."
            except subprocess.TimeoutExpired:
                return "Execution timed out (30s)."
            except Exception as e:
                return f"Run failed: {e}"
        return f"Direct execution not supported for .{ext} files."

    if action == "info":
        lines = content.count("\n")
        words = len(content.split())
        return f"Code file: {lines} lines, {words} words, {_file_size_str(path)}"

    prompt_map = {
        "explain":   f"Explain this {ext} code clearly:\n\n```{ext}\n{content[:30000]}\n```",
        "review":    f"Review this {ext} code for bugs, issues, and improvements:\n\n```{ext}\n{content[:30000]}\n```",
        "fix":       f"Fix any bugs in this {ext} code and return the corrected version:\n\n```{ext}\n{content[:30000]}\n```",
        "optimize":  f"Optimize this {ext} code for performance and readability:\n\n```{ext}\n{content[:30000]}\n```",
        "document":  f"Add proper documentation/comments to this {ext} code:\n\n```{ext}\n{content[:30000]}\n```",
        "summarize": f"Summarize what this {ext} code does:\n\n```{ext}\n{content[:30000]}\n```",
        "test":      f"Write unit tests for this {ext} code:\n\n```{ext}\n{content[:30000]}\n```",
    }

    instruction = params.get("instruction", "")
    if action not in prompt_map:
        prompt = f"{action}\n\n```{ext}\n{content[:30000]}\n```"
        if instruction:
            prompt = f"{instruction}\n\n```{ext}\n{content[:30000]}\n```"
    else:
        prompt = prompt_map[action]

    try:
        model    = _gemini_client()
        response = model.generate_content(prompt)
        result   = response.text.strip()

        if action in ("fix", "optimize", "document") and params.get("save", True):
            out = _output_path(path, action)
            code_match = re.search(r"```(?:\w+)?\n(.*?)```", result, re.DOTALL)
            code_to_save = code_match.group(1) if code_match else result
            out.write_text(code_to_save, encoding="utf-8")
            return f"{result[:400]}...\n\nSaved: {out.name}"
        return result
    except Exception as e:
        return f"AI processing failed: {e}"

def _process_audio(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "transcribe"
    try:
        if action == "info":
            info   = _media_info(path)
            stream = next((x for x in info.get("streams", []) if x.get("codec_type") == "audio"), None)
            if not stream:
                return f"Audio file: {_file_size_str(path)} (install ffmpeg for more detail)"
            return f"Audio: {_length(info)}, {stream.get('channels')} ch, {stream.get('sample_rate')}Hz, {_file_size_str(path)}"

        if action == "transcribe":
            from core.stt import transcribe_file
            result = transcribe_file(path)
            if not result:
                return "I heard no speech in that recording."
            if not params.get("save", True):
                return result
            out = _output_path(path, "transcript", ".txt")
            out.write_text(result, encoding="utf-8")
            return f"Transcription saved: {out.name}\n\nPreview: {result[:300]}"

        if action == "convert":
            fmt = _media_format(params, "mp3")
            out = _output_path(path, "converted", f".{fmt}")
            _ffmpeg(["-i", path], out)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"

        if action == "trim":
            out = _output_path(path, "trim")
            _ffmpeg(["-i", path, *_trim_args(params)], out)
            return f"Trimmed. Saved: {out.name}"
    except Exception as e:
        return f"Audio {action} failed: {e}"
    return f"Unknown audio action: '{action}'. Try: transcribe, info, convert, trim"


def _media_format(params: dict, default: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(params.get("format") or default).lower()) or default


def _process_video(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "info"
    try:
        if action == "info":
            info   = _media_info(path)
            stream = next((x for x in info.get("streams", []) if x.get("codec_type") == "video"), None)
            if not stream:
                return f"Video file: {_file_size_str(path)} (install ffmpeg for more detail)"
            return (f"Video: {_length(info)}, {stream.get('width', '?')}x{stream.get('height', '?')}, "
                    f"{stream.get('r_frame_rate', '?')} fps, {_file_size_str(path)}")

        if action == "extract_audio":
            out = _output_path(path, "audio", ".mp3")
            _ffmpeg(["-i", path, "-q:a", "0", "-map", "a"], out)
            return f"Audio extracted. Saved: {out.name}"

        if action == "trim":
            out = _output_path(path, "trim")
            _ffmpeg(["-i", path, *_trim_args(params), "-c", "copy"], out, 600)
            return f"Trimmed. Saved: {out.name}"

        if action == "extract_frame":
            at  = str(params.get("timestamp") or "00:00:01")
            out = _output_path(path, f"frame_{at.replace(':', '')}", ".jpg")
            _ffmpeg(["-i", path, "-ss", at, "-vframes", "1"], out, 60)
            if not out.exists():
                return f"Video extract_frame failed: the video has no picture at {at}."
            return f"Frame extracted at {at}. Saved: {out.name}"

        if action == "compress":
            crf = int(params.get("quality") or 28)
            out = _output_path(path, f"compressed_crf{crf}", ".mp4")
            _ffmpeg(["-i", path, "-c:v", "libx264", "-crf", crf, "-preset", "medium", "-c:a", "copy"], out, 1800)
            return f"Compressed: {_file_size_str(path)} → {_file_size_str(out)}. Saved: {out.name}"

        if action == "transcribe":
            with tempfile.TemporaryDirectory() as tmp:
                sound = Path(tmp) / f"{path.stem}.wav"
                _ffmpeg(["-i", path, "-map", "a", "-ac", "1", "-ar", "16000"], sound)
                result = _process_audio(sound, "transcribe", {**params, "save": False}, speak)
            if result.startswith(("Audio transcribe failed", "I heard no speech")) or not params.get("save", True):
                return result
            out = _output_path(path, "transcript", ".txt")
            out.write_text(result, encoding="utf-8")
            return f"Transcription saved: {out.name}\n\nPreview: {result[:300]}"

        if action == "convert":
            fmt = _media_format(params, "mp4")
            out = _output_path(path, "converted", f".{fmt}")
            _ffmpeg(["-i", path], out, 1800)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
    except Exception as e:
        return f"Video {action} failed: {e}"
    return f"Unknown video action: '{action}'. Try: info, trim, extract_audio, extract_frame, compress, transcribe, convert"


def _process_archive(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "list"

    if action == "list":
        try:
            import zipfile, tarfile
            ext = path.suffix.lower()
            if ext == ".zip":
                with zipfile.ZipFile(path) as z:
                    names = z.namelist()
            elif ext in (".tar", ".gz", ".bz2", ".xz"):
                with tarfile.open(path) as t:
                    names = t.getnames()
            else:
                return f"Unsupported archive format: {ext}"
            preview = "\n".join(names[:30])
            suffix  = f"\n... and {len(names)-30} more" if len(names) > 30 else ""
            return f"Archive contains {len(names)} files:\n{preview}{suffix}"
        except Exception as e:
            return f"List failed: {e}"

    if action == "extract":
        dest = Path(params.get("destination", str(path.parent / path.stem)))
        dest.mkdir(parents=True, exist_ok=True)
        try:
            # "data" refuses members that would land outside `dest`; zip files are always kept inside it.
            safe = {} if path.suffix.lower() == ".zip" else {"filter": "data"}
            shutil.unpack_archive(path, dest, **safe)
            return f"Extracted to: {dest}"
        except Exception as e:
            return f"Extract failed: {e}"

    return f"Unknown archive action: '{action}'. Try: list, extract"

def _process_pptx(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "summarize"

    def _read_pptx_text() -> str:
        try:
            from pptx import Presentation
            prs  = Presentation(path)
            text = []
            for i, slide in enumerate(prs.slides, 1):
                slide_text = f"\n--- Slide {i} ---\n"
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        slide_text += shape.text.strip() + "\n"
                text.append(slide_text)
            return "\n".join(text)
        except Exception as e:
            raise RuntimeError(f"could not open the presentation: {e}") from e

    if action in ("summarize", "extract_text", "analyze"):
        text = _read_pptx_text()
        if action == "extract_text":
            out = _output_path(path, "text", ".txt")
            out.write_text(text, encoding="utf-8")
            return f"Text extracted. Saved: {out.name}"
        try:
            model    = _gemini_client()
            prompt   = f"{'Summarize' if action == 'summarize' else 'Analyze'} this presentation:\n{text[:30000]}"
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"AI processing failed: {e}"

    return f"Unknown PPTX action: '{action}'. Try: summarize, extract_text, analyze"

def file_processor(parameters: dict, player=None, speak=None) -> str:
    file_path_str = parameters.get("file_path", "").strip()
    if not file_path_str:
        return "No file path provided."

    path = Path(file_path_str)
    if not path.exists():
        return f"File not found: {file_path_str}"
    if not path.is_file():
        return f"Path is not a file: {file_path_str}"

    file_type   = _detect_type(path)
    action      = (parameters.get("action") or "").lower().strip()
    instruction = parameters.get("instruction", "")
    params      = {**parameters, "instruction": instruction}

    log_msg = f"[FileProcessor] {file_type.upper()} | {path.name} | action={action or 'auto'}"
    print(log_msg)
    if player:
        player.write_log(log_msg)

    if file_type == "unknown":
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")[:10000]
            model   = _gemini_client()
            prompt  = f"File: {path.name}\nContent preview:\n{content}\n\nTask: {action or instruction or 'Describe what this file contains and what can be done with it.'}"
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"Unknown file type ({path.suffix}). Could not process: {e}"

    dispatch = {
        "image":   _process_image,
        "pdf":     _process_pdf,
        "docx":    lambda p, a, pm, s: _process_text_doc(p, "docx", a, pm, s),
        "text":    lambda p, a, pm, s: _process_text_doc(p, "text", a, pm, s),
        "csv":     lambda p, a, pm, s: _process_data(p, "csv",   a, pm, s),
        "excel":   lambda p, a, pm, s: _process_data(p, "excel", a, pm, s),
        "json":    _process_json,
        "xml":     _process_xml,
        "code":    _process_code,
        "audio":   _process_audio,
        "video":   _process_video,
        "archive": _process_archive,
        "pptx":    _process_pptx,
    }

    handler = dispatch.get(file_type)
    if not handler:
        return f"Unsupported file type: {file_type}"

    try:
        result = handler(path, action, params, speak)
        return result or "Done."
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Processing failed: {e}"