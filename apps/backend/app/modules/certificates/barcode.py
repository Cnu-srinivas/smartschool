"""Code 128 barcodes as SVG, in pure Python (no dependency).

- Code set C is used for an even number (>= 4) of digits only, Code set B otherwise
  (printable ASCII 32-126). Other characters cannot be encoded: :func:`code128_svg` returns
  ``None`` and the card is printed without a barcode.
- The SVG contains only rectangles (no text, no user data), so it is safe to inline.
"""

from __future__ import annotations

# Bar/space widths (in modules) of the 107 Code 128 symbols; index = symbol value.
PATTERNS: tuple[str, ...] = (
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312",
    "132212", "221213", "221312", "231212", "112232", "122132", "122231", "113222",
    "123122", "123221", "223211", "221132", "221231", "213212", "223112", "312131",
    "311222", "321122", "321221", "312212", "322112", "322211", "212123", "212321",
    "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121",
    "313121", "211331", "231131", "213113", "213311", "213131", "311123", "311321",
    "331121", "312113", "312311", "332111", "314111", "221411", "431111", "111224",
    "111422", "121124", "121421", "141122", "141221", "112214", "112412", "122114",
    "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112",
    "421211", "212141", "214121", "412121", "111143", "111341", "131141", "114113",
    "114311", "411113", "411311", "113141", "114131", "311141", "411131", "211412",
    "211214", "211232", "2331112",
)  # fmt: skip
START_B = 104
START_C = 105
STOP = 106
QUIET_ZONE = 10  # modules on each side


def encode(value: str) -> list[int] | None:
    """Symbol values (start, data, checksum, stop) or ``None`` if not encodable."""
    if not value:
        return None
    if value.isdigit() and value.isascii() and len(value) % 2 == 0 and len(value) >= 4:
        data = [int(value[i : i + 2]) for i in range(0, len(value), 2)]
        start = START_C
    elif all(32 <= ord(ch) <= 126 for ch in value):
        data = [ord(ch) - 32 for ch in value]
        start = START_B
    else:
        return None
    checksum = (start + sum(weight * v for weight, v in enumerate(data, start=1))) % 103
    return [start, *data, checksum, STOP]


def modules(symbols: list[int]) -> list[tuple[bool, int]]:
    """``[(is_bar, width), ...]`` for the symbol sequence (bars and spaces alternate)."""
    out: list[tuple[bool, int]] = []
    for symbol in symbols:
        for index, width in enumerate(PATTERNS[symbol]):
            out.append((index % 2 == 0, int(width)))
    return out


def code128_svg(value: str, *, height: int = 40, module_width: int = 1) -> str | None:
    symbols = encode(value)
    if symbols is None:
        return None
    x = QUIET_ZONE * module_width
    rects: list[str] = []
    for is_bar, width in modules(symbols):
        w = width * module_width
        if is_bar:
            rects.append(f'<rect x="{x}" y="0" width="{w}" height="{height}"/>')
        x += w
    total = x + QUIET_ZONE * module_width
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {height}" '
        f'preserveAspectRatio="none" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{height}" fill="#fff"/><g fill="#000">'
        + "".join(rects)
        + "</g></svg>"
    )
