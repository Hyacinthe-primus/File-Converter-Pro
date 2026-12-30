"""Single source of truth for Advanced Conversions tracking metadata.

Each Advanced Conversion maps to ``(category_counter, specific_stat, type_flag)``:

* ``category_counter`` counts every successful conversion in that family.
* ``specific_stat`` optionally counts conversions for a dedicated achievement.
* ``type_flag`` marks that this conversion type has been used at least once.

Adding a conversion here automatically updates achievement thresholds,
descriptions, default statistics and the achievements manager reset keys.
This module must stay free of UI/converter imports so both the achievements
package and the standalone achievements manager can consume it.
"""

from __future__ import annotations

# Each entry: conversion key -> (category_counter, specific_stat, type_flag)
ADVANCED_CONVERSION_MAP: dict[str, tuple[str, str | None, str]] = {
    # Documents (23 types)
    "txt_to_pdf": ("adv_doc_conversions", None, "adv_txt_to_pdf"),
    "rtf_to_pdf": ("adv_doc_conversions", None, "adv_rtf_to_pdf"),
    "txt_to_docx": ("adv_doc_conversions", None, "adv_txt_to_docx"),
    "rtf_to_docx": ("adv_doc_conversions", None, "adv_rtf_to_docx"),
    "csv_to_json": ("adv_doc_conversions", "adv_csv_json_conversions", "adv_csv_to_json"),
    "json_to_csv": ("adv_doc_conversions", "adv_csv_json_conversions", "adv_json_to_csv"),
    "xlsx_to_pdf": ("adv_doc_conversions", "adv_xlsx_to_pdf", "adv_xlsx_to_pdf_flag"),
    "xlsx_to_json": ("adv_doc_conversions", None, "adv_xlsx_to_json"),
    "xlsx_to_csv": ("adv_doc_conversions", None, "adv_xlsx_to_csv"),
    "pptx_to_pdf": ("adv_doc_conversions", "adv_pptx_to_pdf", "adv_pptx_to_pdf_flag"),
    "markdown_to_html": ("adv_doc_conversions", None, "adv_markdown_to_html"),
    "markdown_to_pdf": ("adv_doc_conversions", None, "adv_markdown_to_pdf"),
    "markdown_to_docx": ("adv_doc_conversions", None, "adv_markdown_to_docx"),
    "html_to_markdown": ("adv_doc_conversions", None, "adv_html_to_markdown"),
    "html_to_pdf": ("adv_doc_conversions", "adv_html_to_pdf", "adv_html_to_pdf_flag"),
    "pdf_to_html": ("adv_doc_conversions", None, "adv_pdf_to_html"),
    "epub_to_pdf": ("adv_doc_conversions", "adv_epub_to_pdf", "adv_epub_to_pdf_flag"),
    "odt_to_docx": ("adv_doc_conversions", None, "adv_odt_to_docx"),
    "ods_to_xlsx": ("adv_doc_conversions", None, "adv_ods_to_xlsx"),
    "odp_to_pptx": ("adv_doc_conversions", None, "adv_odp_to_pptx"),
    "odt_to_pdf": ("adv_doc_conversions", None, "adv_odt_to_pdf"),
    "ods_to_pdf": ("adv_doc_conversions", None, "adv_ods_to_pdf"),
    "odp_to_pdf": ("adv_doc_conversions", None, "adv_odp_to_pdf"),
    # Images (13 types, matching the Advanced Conversions image buttons)
    "image_to_png": ("adv_image_conversions", None, "adv_image_to_png"),
    "image_to_jpeg": ("adv_image_conversions", None, "adv_image_to_jpeg"),
    "image_to_jpg": ("adv_image_conversions", None, "adv_image_to_jpg"),
    "image_to_bmp": ("adv_image_conversions", None, "adv_image_to_bmp"),
    "image_to_heic": ("adv_image_conversions", "adv_heic_conversions", "adv_image_to_heic"),
    "image_to_webp": ("adv_image_conversions", None, "adv_image_to_webp"),
    "image_to_tiff": ("adv_image_conversions", None, "adv_image_to_tiff"),
    "image_to_psd": ("adv_image_conversions", None, "adv_image_to_psd"),
    "image_to_svg": ("adv_image_conversions", None, "adv_image_to_svg"),
    "image_to_avif": ("adv_image_conversions", None, "adv_image_to_avif"),
    "image_to_j2k": ("adv_image_conversions", None, "adv_image_to_j2k"),
    "image_to_dng": ("adv_image_conversions", None, "adv_image_to_dng"),
    "image_to_ico": ("adv_image_conversions", "adv_image_to_ico", "adv_image_to_ico_flag"),
    # Video (9 types: video->video + video->audio)
    "video_to_mp4": ("adv_video_conversions", None, "adv_video_to_mp4"),
    "video_to_webm": ("adv_video_conversions", None, "adv_video_to_webm"),
    "video_to_mkv": ("adv_video_conversions", None, "adv_video_to_mkv"),
    "video_to_mov": ("adv_video_conversions", None, "adv_video_to_mov"),
    "video_to_avi": ("adv_video_conversions", None, "adv_video_to_avi"),
    "video_to_mp3": ("adv_audio_conversions", "adv_video_to_audio", "adv_video_to_mp3"),
    "video_to_wav": ("adv_audio_conversions", "adv_video_to_audio", "adv_video_to_wav"),
    "video_to_aac": ("adv_audio_conversions", "adv_video_to_audio", "adv_video_to_aac"),
    "video_to_flac": ("adv_audio_conversions", "adv_video_to_audio", "adv_video_to_flac"),
    # Audio (6 types)
    "audio_to_mp3": ("adv_audio_conversions", None, "adv_audio_to_mp3"),
    "audio_to_wav": ("adv_audio_conversions", None, "adv_audio_to_wav"),
    "audio_to_aac": ("adv_audio_conversions", None, "adv_audio_to_aac"),
    "audio_to_ogg": ("adv_audio_conversions", None, "adv_audio_to_ogg"),
    "audio_to_flac": ("adv_audio_conversions", None, "adv_audio_to_flac"),
    "audio_to_m4a": ("adv_audio_conversions", None, "adv_audio_to_m4a"),
}

ADVANCED_IMAGE_TYPE_FLAGS = tuple(
    flag
    for key, (_, _, flag) in ADVANCED_CONVERSION_MAP.items()
    if key.startswith("image_to_") and flag
)
ADVANCED_VIDEO_TYPE_FLAGS = tuple(
    flag
    for key, (_, _, flag) in ADVANCED_CONVERSION_MAP.items()
    if key.startswith("video_to_") and flag
)
ADVANCED_OPENDOCUMENT_TYPE_FLAGS = tuple(
    flag
    for key, (_, _, flag) in ADVANCED_CONVERSION_MAP.items()
    if key.startswith(("odt_to_", "ods_to_", "odp_to_")) and flag
)
ADVANCED_ALL_TYPE_FLAGS = tuple(flag for _, _, flag in ADVANCED_CONVERSION_MAP.values() if flag)

ADVANCED_COUNTER_STATS = (
    "adv_total_conversions",
    "adv_doc_conversions",
    "adv_image_conversions",
    "adv_audio_conversions",
    "adv_video_conversions",
)
ADVANCED_COMPUTED_STATS = (
    "adv_image_types_used",
    "adv_video_types_used",
)
ADVANCED_SPECIFIC_STATS = tuple(
    dict.fromkeys(specific for _, specific, _ in ADVANCED_CONVERSION_MAP.values() if specific)
)
ADVANCED_TYPE_FLAGS = tuple(dict.fromkeys(ADVANCED_ALL_TYPE_FLAGS))
ADVANCED_STAT_KEYS = tuple(
    dict.fromkeys(
        ADVANCED_COUNTER_STATS
        + ADVANCED_COMPUTED_STATS
        + ADVANCED_SPECIFIC_STATS
        + ADVANCED_TYPE_FLAGS
    )
)


def advanced_type_count(prefix: str | None = None) -> int:
    """Return the number of tracked Advanced Conversion types.

    Pass ``"image_to_"`` or ``"video_to_"`` to count a specific conversion family.
    """
    return sum(
        1
        for key, (_, _, flag) in ADVANCED_CONVERSION_MAP.items()
        if flag and (prefix is None or key.startswith(prefix))
    )
