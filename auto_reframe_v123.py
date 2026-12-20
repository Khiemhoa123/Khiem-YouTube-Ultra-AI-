"""Optional, editable composition fitting, independent of logos.

All unapproved footage is fit without cutting the foreground. Modest centered
cropping is permitted only for explicitly selected, authorized source files.
This module handles basic fit. Opt-in per-shot crop coordinates are handled
separately by smart_reframe_v133; source media remains unchanged.
"""
import json
import math
import os
from pathlib import Path

MODE_OFF = "Tắt"
MODE_FIT = "Tự căn khung"
MODE_SMART = "Căn khung thông minh"
MODE_LIMIT = 120.0


def enabled(config):
    return config.get("reframe_mode", MODE_OFF) in (MODE_FIT, MODE_SMART)


def source_key(path):
    return os.path.normcase(str(Path(path).expanduser().resolve()))


def approved_files(config):
    try:
        key = "smart_reframe_approved" if config.get("reframe_mode") == MODE_SMART else "reframe_approved"
        raw = json.loads(str(config.get(key, "[]")))
    except (TypeError, ValueError):
        return set()
    if not isinstance(raw, list):
        return set()
    return {source_key(p) for p in raw if isinstance(p, str) and p}


def max_zoom(config):
    try:
        value = float(config.get("reframe_max_zoom", MODE_LIMIT))
    except (ValueError, TypeError):
        raise ValueError("AUTO REFRAME: Giới hạn zoom từ 100 đến 120%.")
    if not math.isfinite(value) or not 100 <= value <= MODE_LIMIT:
        raise ValueError("AUTO REFRAME: Giới hạn zoom từ 100 đến 120%.")
    return value / 100


def display_ratio(info):
    visual = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    try:
        width, height = float(visual["width"]), float(visual["height"])
        if width <= 0 or height <= 0:
            return None
        ratio = width / height
        sar = str(visual.get("sample_aspect_ratio", "1:1")).split(":")
        if len(sar) == 2:
            try:
                a, b = map(float, sar)
                if a > 0 and b > 0:
                    ratio *= a / b
            except (TypeError, ValueError):
                pass
        rotation = visual.get("tags", {}).get("rotate", 0)
        for side in visual.get("side_data_list", []):
            if "rotation" in side:
                rotation = side["rotation"]
        if abs(float(rotation)) % 180 == 90:
            ratio = 1 / ratio
        return ratio if math.isfinite(ratio) and ratio > 0 else None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def settings(config, source, info, interview=False):
    """Return per-clip editable scale and canvas settings, or None for legacy."""
    if not enabled(config) or interview:
        return None
    ratio = display_ratio(info)
    try:
        w, h = map(float, str(config.get("res", "1920x1080")).split("x"))
        target = w / h
        if not math.isfinite(target) or target <= 0:
            raise ValueError()
    except (ValueError, ZeroDivisionError):
        target = 16 / 9
    if ratio is None:
        # Unknown geometry: don't crop or stretch the source.
        return {"scale": 1.0, "blur": False, "approved": False}
    allow_crop = source_key(source) in approved_files(config)
    fill = max(ratio / target, target / ratio)
    limit = max_zoom(config)
    scale = 1.0
    if allow_crop and config.get("reframe_mode") != MODE_SMART:
        # Only center-fill when the required increase is modest. Severe
        # aspect-ratio mismatch is kept fit with a soft background.
        scale = min(limit, fill) if fill <= limit + 1e-9 else 1.0
        # Honor the existing video zoom preference ONLY on selected files.
        requested = float(config.get("vz", 100)) / 100
        if math.isfinite(requested):
            scale = min(limit, max(scale, requested, 1.0))
    return {"scale": scale, "blur": fill > 1.025 and scale + .005 < fill,
            "approved": allow_crop}
