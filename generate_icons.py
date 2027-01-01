"""Generate the PWA's app icons with Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw

folder = Path(__file__).parent / "mobile"
for size in (192, 512):
    image = Image.new("RGB", (size, size), "#123b3a")
    draw = ImageDraw.Draw(image)
    scale = size / 100
    def box(values):
        return tuple(round(v * scale) for v in values)
    draw.rounded_rectangle(box((42, 23, 58, 55)), radius=round(8 * scale), fill="#e4f3e9")
    draw.arc(box((34, 36, 66, 66)), 0, 180, fill="#e4f3e9", width=round(3 * scale))
    draw.line(box((34, 46, 34, 51)), fill="#e4f3e9", width=round(3 * scale))
    draw.line(box((66, 46, 66, 51)), fill="#e4f3e9", width=round(3 * scale))
    draw.line(box((50, 65, 50, 74)), fill="#e4f3e9", width=round(3 * scale))
    draw.line(box((42, 74, 58, 74)), fill="#e4f3e9", width=round(3 * scale))
    image.save(folder / f"icon-{size}.png")

