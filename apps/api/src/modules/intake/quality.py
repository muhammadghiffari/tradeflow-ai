"""Can a person and a model read this scan or photo? Measured with Pillow only, before any model sees it.

The limits come from sample pages that were blurred, darkened and faded step by step (tests/intake/test_quality.py),
not from real phone photos. So only a picture that is clearly useless is refused; a doubtful one gets a warning.
shortcut: glare, folds, a tilted page and a cut-off edge are not measured, add them when real photos show the need.
"""

from PIL import Image, ImageFilter

EDGE = 1288  # pixels on the longest side, the size that the models see
ADVICE = {  # problem -> how the page is, and what helps
    "small": "has too few pixels. Move closer until the page fills the picture, or scan it at 200 dpi or more",
    "dark": "is too dark. Use more light, and keep your own shadow off the page",
    "blurred": "is blurred. Hold the camera still and tap on the text to focus, or use a scanner",
    "faint": "has very little contrast. Use more light, or a darker setting of the scanner",
    "uneven": "is much darker in one part. Lay it flat in even light, and leave the table out of the picture",
}


def measure(image: Image.Image, pixels: int | None = None) -> tuple[str, bool] | None:
    """(problem, useless), or None for a good picture and for an empty page.

    pixels: the longest side of the original scan, when `image` is a rendering of it."""
    size = pixels or max(image.size)
    grey = image.convert("L")
    grey.thumbnail((EDGE, EDGE), Image.LANCZOS)
    paper = _level(grey, 0.9)
    contrast = paper - _level(grey, 0.002)
    if paper < 60:
        return "dark", True
    if contrast < 8:  # nothing is written here, like the back of a page
        return None
    if size < 600:
        return "small", True
    if contrast < 0.2 * paper:  # too little to judge the sharpness: maybe print that shines through from the back
        return "faint", False
    # the strongest edges compared with the contrast, so that a dark picture does not look blurred
    edges = grey.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128)).crop(
        (2, 2, grey.width - 2, grey.height - 2))
    sharpness = max(_level(edges, 0.998) - 128, 128 - _level(edges, 0.002)) / contrast
    if sharpness < 0.1:
        return "blurred", True
    if size < 1000:
        return "small", False
    if paper < 130:
        return "dark", False
    if sharpness < 0.4:
        return "blurred", False
    width, height = grey.width // 4, grey.height // 4
    parts = [_level(grey.crop((x * width, y * height, (x + 1) * width, (y + 1) * height)), 0.9)
             for x in range(4) for y in range(4)]
    return ("uneven", False) if min(parts) < 0.6 * max(parts) else None


def _level(grey: Image.Image, share: float) -> int:
    """The brightness that this share of the pixels does not exceed."""
    counts, seen = grey.histogram(), 0
    wanted = sum(counts) * share
    for level, count in enumerate(counts):
        seen += count
        if seen >= wanted:
            return level
    return 255
