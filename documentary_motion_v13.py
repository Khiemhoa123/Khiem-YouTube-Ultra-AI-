"""Smooth centered motion for the documentary MP4 / 60-second preview."""
from __future__ import annotations

VERSION = "smooth-zoom-v2"


def zoom_range(effect, seconds, max_zoom=1.05):
    # Match the native CapCut endpoint scale; only the raster interpolation
    # changes. Title cards are still because the planner marks them still.
    if effect not in ("Zoom in", "Zoom out") or seconds <= 0:
        return 1.0, 1.0
    z = max(1.0, float(max_zoom))
    return (1.0, z) if effect == "Zoom in" else (z, 1.0)


def perspective(a, b, frames):
    """Resample the aperture at floating-point coordinates every frame.
    Unlike zoompan, no integer crop size/position is recomputed.
    """
    n = max(1, int(frames)-1)
    z = f"({a:.9f}+({b-a:.9f})*(1-cos(PI*on/{n}))/2)"
    # The corners in source coordinates map to the output's four corners.
    x = f"W*(1-1/{z})/2"
    y = f"H*(1-1/{z})/2"
    return (f"perspective=x0='{x}':y0='{y}':"
            f"x1='W-({x})':y1='{y}':x2='{x}':y2='H-({y})':"
            f"x3='W-({x})':y3='H-({y})':sense=source:interpolation=cubic:eval=frame")


def filtergraph(w, h, a, b, frames):
    fit = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:"
           f"force_divisible_by=2:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
           "setsar=1,format=yuv444p")
    # Work at full chroma resolution, then downsample after motion.
    return fit + ("," + perspective(a,b,frames) if a != b else "") + ",format=yuv420p"

