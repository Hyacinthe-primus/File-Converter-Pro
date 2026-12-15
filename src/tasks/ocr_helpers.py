"""
tasks/ocr_helpers.py
File Converter Pro

Headless OCR helpers for watch folders and scheduled tasks.

When a task sets ocr = true, image → PDF conversions produce searchable
PDFs through scanlayer, using the orientation configured in the app. Images
scanlayer cannot read fall back to a plain image embed, exactly like the
interactive OCR path.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import tempfile
import threading

from utils.conversion_pipeline import run_conversion_pipeline
from utils.pdf_artifacts import validate_pdf_artifact

logger = logging.getLogger(__name__)

OCR_MERGE_WORKERS = 4
OCR_STAGE_PREFIX = "~fcp_ocr_"
OCR_LANGUAGES = ("fra", "eng")
_OCR_STATE = threading.local()


def _state():
    state = getattr(_OCR_STATE, "value", None)
    if state is None:
        begin_ocr_operation()
        state = _OCR_STATE.value
    return state


def begin_ocr_operation():
    """Start a clean per-operation OCR issue/language report for this thread."""
    _OCR_STATE.value = {
        "issues": [],
        "warnings": [],
        "lang_checked": False,
        "lang": None,
        "lang_missing": None,
        "lang_error": None,
    }


def _record_issue(code, **details):
    issue = {"code": code, **details}
    issues = _state()["issues"]
    if issue not in issues:
        issues.append(issue)


def _record_warning(code, **details):
    warning = {"code": code, **details}
    warnings = _state()["warnings"]
    if warning not in warnings:
        warnings.append(warning)


def get_ocr_issues():
    return [dict(item) for item in _state()["issues"]]


def get_ocr_warnings():
    return [dict(item) for item in _state()["warnings"]]


def _reason_text(exc):
    text = str(exc).strip() or type(exc).__name__
    return text.splitlines()[0]


def _scanlayer_tesseract_languages():
    from scanlayer.utils.validators import _list_tesseract_languages

    return _list_tesseract_languages()


def resolve_ocr_language():
    """Return (lang, missing_language, unavailable_reason) for fra/eng packs."""
    try:
        available = set(_scanlayer_tesseract_languages())
    except Exception as exc:
        return None, None, _reason_text(exc)
    selected = [code for code in OCR_LANGUAGES if code in available]
    missing = [code for code in OCR_LANGUAGES if code not in available]
    if not selected:
        return None, None, "Tesseract language packs 'fra' and 'eng' are not installed."
    return "+".join(selected), (missing[0] if missing else None), None


def get_ocr_language(*, force_refresh=False):
    state = _state()
    if force_refresh or not state["lang_checked"]:
        lang, missing, error = resolve_ocr_language()
        state.update(
            lang=lang,
            lang_missing=missing,
            lang_error=error,
            lang_checked=True,
        )
        if missing:
            _record_warning("language_missing", missing=missing, lang=lang)
        if error:
            _record_issue("unavailable", reason=error)
    return state["lang"]


def is_tesseract_environment_error(exc):
    if type(exc).__name__ == "TesseractEnvironmentError":
        return True
    try:
        from scanlayer.utils.validators import TesseractEnvironmentError
    except Exception:
        return False
    return isinstance(exc, TesseractEnvironmentError)


def mark_ocr_unavailable(reason):
    state = _state()
    reason = _reason_text(reason)
    state.update(lang=None, lang_error=reason, lang_checked=True)
    _record_issue("unavailable", reason=reason)


def is_animated_gif(path):
    try:
        from PIL import Image

        with Image.open(path) as img:
            return (img.format or "").upper() == "GIF" and int(getattr(img, "n_frames", 1) or 1) > 1
    except Exception:
        return False


def is_multipage_tiff(path):
    try:
        from PIL import Image

        with Image.open(path) as img:
            return (img.format or "").upper() == "TIFF" and int(getattr(img, "n_frames", 1) or 1) > 1
    except Exception:
        return False


def record_animated_gif(filename):
    _record_issue("animated_gif", filename=filename)


def record_ocr_exception(exc, *, filename="", source_path=None):
    reason = _reason_text(exc)
    if is_tesseract_environment_error(exc):
        mark_ocr_unavailable(reason)
        return "unavailable"
    if source_path and is_animated_gif(source_path):
        _record_issue("animated_gif", filename=filename or os.path.basename(source_path))
        return "animated_gif"
    _record_issue("failed", filename=filename, reason=reason)
    return "failed"


def describe_ocr_item(item):
    code = item.get("code")
    if code == "language_missing":
        return f"OCR language pack '{item.get('missing')}' is missing; using {item.get('lang')}."
    if code == "unavailable":
        return f"OCR is unavailable: {item.get('reason', '')}"
    if code == "animated_gif":
        return f"OCR skipped for {item.get('filename')}: animated GIF; only the first frame was included."
    if code == "no_text":
        return f"OCR found no text in {item.get('filename')}; embedded as a plain image."
    if code == "failed":
        filename = item.get("filename")
        reason = item.get("reason", "")
        return f"OCR failed for {filename}: {reason}" if filename else f"OCR failed: {reason}"
    return str(item)


def _valid_pdf_exists(path):
    return os.path.exists(path) and validate_pdf_artifact(path)[0]


def resolve_orientation(raw=None):
    """Map the ocr_orientation config string to the scanlayer orientation.

    "auto" -> None (auto-detect), "none"/empty -> "none" (disabled),
    otherwise -> float angle in degrees. When *raw* is None the value is read
    from the app config.
    """
    if raw is None:
        try:
            from config import ConfigManager

            raw = ConfigManager().load_config().get("ocr_orientation", "auto")
        except Exception:
            raw = "auto"

    if isinstance(raw, bool):
        return "none" if raw is False else None
    if raw is None:
        return "none"
    value = str(raw).strip()
    if not value or value == "auto":
        return None
    if value == "none":
        return "none"
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def configure_scanlayer(raw_orientation=None, *, include_tesseract=False):
    """Resolve Tesseract, hide its console, and return the orientation value."""
    import scanlayer

    from external_binaries import resolve_binary
    from utils.tesseract_console import suppress_tesseract_console

    tesseract = resolve_binary("tesseract")
    if tesseract:
        scanlayer.configure(tesseract_cmd=tesseract)

    suppress_tesseract_console()
    get_ocr_language(force_refresh=True)
    orientation = resolve_orientation(raw_orientation)
    if include_tesseract:
        return tesseract, orientation
    return orientation


def _run_staged_pdf(destination: str, engine) -> tuple[bool, str]:
    result = run_conversion_pipeline(
        destination,
        [("OCR", engine)],
        validate_pdf_artifact,
        stage_mode="file",
        staged_prefix=OCR_STAGE_PREFIX,
        staged_suffix=".pdf",
        include_engine_labels=False,
    )
    return result.success, result.error


def image_ocr_able(src: str, out_pdf: str, orientation) -> bool:
    """OCR one image into *out_pdf*; True when text was found."""
    import scanlayer

    from utils.image_formats import decodable_image_path

    filename = os.path.basename(src)
    lang = get_ocr_language()
    if not lang:
        return False
    try:
        if is_animated_gif(src):
            _record_issue("animated_gif", filename=filename)
            return False
        if is_multipage_tiff(src):
            result = scanlayer.convert_merge(
                [src],
                out_pdf,
                lang=lang,
                orientation=orientation,
                force=True,
                workers=OCR_MERGE_WORKERS,
            )
        else:
            with decodable_image_path(src) as readable:
                result = scanlayer.convert(
                    input_path=readable,
                    output_path=out_pdf,
                    lang=lang,
                    orientation=orientation,
                    force=True,
                )
        if not getattr(result, "words_count", 0):
            _record_issue("no_text", filename=filename)
            return False
        valid, reason = validate_pdf_artifact(out_pdf)
        if not valid:
            logger.warning("[OCR] %s produced an invalid PDF (%s); falling back to plain PDF", src, reason)
            _record_issue("failed", filename=filename, reason=f"invalid PDF: {reason}")
            with contextlib.suppress(OSError):
                os.remove(out_pdf)
            return False
        return True
    except Exception as e:
        category = record_ocr_exception(e, filename=filename, source_path=src)
        logger.warning("[OCR] %s failed (%s), falling back to plain PDF: %s", src, category, describe_ocr_item(
            {"code": category, "filename": filename, "reason": _reason_text(e)}
        ))
        return False


def embed_image_in_pdf(src: str, out_pdf: str) -> None:
    """Embed an image (all TIFF frames for multi-page TIFF) into a plain PDF."""
    import fitz

    from utils.image_formats import decodable_image_path

    pdf = fitz.open()
    if is_multipage_tiff(src):
        import io

        from PIL import Image, ImageSequence

        with Image.open(src) as img:
            for frame in ImageSequence.Iterator(img):
                buf = io.BytesIO()
                frame.convert("RGB").save(buf, format="PNG")
                data = buf.getvalue()
                with fitz.open(stream=data, filetype="png") as frame_doc:
                    rect = frame_doc[0].rect
                page = pdf.new_page(width=rect.width, height=rect.height)
                page.insert_image(rect, stream=data)
    else:
        with decodable_image_path(src) as readable:
            img = fitz.open(readable)
            rect = img[0].rect
            page = pdf.new_page(width=rect.width, height=rect.height)
            page.insert_image(rect, filename=readable)
            img.close()
    pdf.save(out_pdf)
    pdf.close()


def image_to_pdf(src: str, out_pdf: str, orientation) -> bool:
    """Convert one image to PDF, using OCR when possible else a plain embed.

    Returns True when OCR produced searchable text, False when the plain
    embed was used. Existing destinations are replaced only after the staged
    PDF validates.
    """
    ocr_used = False

    def engine(target):
        nonlocal ocr_used
        ocr_used = image_ocr_able(src, target, orientation)
        if not ocr_used and not _valid_pdf_exists(target):
            embed_image_in_pdf(src, target)
        return True

    success, error = _run_staged_pdf(out_pdf, engine)
    if not success:
        raise RuntimeError(f"OCR image conversion failed: {error}")
    return ocr_used


def merge_images_with_ocr(files: list[str], out_pdf: str, orientation) -> bool:
    """Merge images into one searchable PDF.

    Fast path: scanlayer's parallel merge. If it cannot handle the batch,
    fall back to one page at a time, where a page OCR cannot read is embedded
    as a plain image. Existing destinations are replaced only after the staged
    PDF validates. Returns True when the destination was written.
    """
    def engine(target):
        if _merge_parallel(files, target, orientation):
            return True
        return _merge_sequential(files, target, orientation)

    success, error = _run_staged_pdf(out_pdf, engine)
    if not success:
        logger.warning("[OCR] Merge failed: %s", error)
        return False
    return True


def _merge_parallel(files: list[str], out_pdf: str, orientation) -> bool:
    import scanlayer

    from utils.image_formats import decodable_image_path

    lang = get_ocr_language()
    if not lang:
        return False
    try:
        with contextlib.ExitStack() as stack:
            readable = [stack.enter_context(decodable_image_path(f)) for f in files]
            scanlayer.convert_merge(
                readable,
                out_pdf,
                lang=lang,
                orientation=orientation,
                force=True,
                workers=OCR_MERGE_WORKERS,
            )
        valid, reason = validate_pdf_artifact(out_pdf)
        if not valid:
            raise RuntimeError(f"invalid PDF: {reason}")
    except Exception as e:
        logger.warning("[OCR] Parallel merge failed, falling back to page-by-page: %s", e)
        with contextlib.suppress(OSError):
            os.remove(out_pdf)
        if is_tesseract_environment_error(e):
            mark_ocr_unavailable(_reason_text(e))
            return False
        gifs = [f for f in files if is_animated_gif(f)]
        if gifs:
            for gif in gifs:
                _record_issue("animated_gif", filename=os.path.basename(gif))
        return False
    return True


def _merge_sequential(files: list[str], out_pdf: str, orientation) -> bool:
    import fitz

    merged = fitz.open()
    temp_dir = tempfile.mkdtemp(prefix="fcp_ocr_merge_")
    try:
        for i, path in enumerate(files):
            page_pdf = os.path.join(temp_dir, f"page_{i}.pdf")
            if not image_ocr_able(path, page_pdf, orientation) and not _valid_pdf_exists(page_pdf):
                embed_image_in_pdf(path, page_pdf)
            with fitz.open(page_pdf) as page:
                merged.insert_pdf(page)
        merged.save(out_pdf)
    finally:
        merged.close()
        shutil.rmtree(temp_dir, ignore_errors=True)
    return True
