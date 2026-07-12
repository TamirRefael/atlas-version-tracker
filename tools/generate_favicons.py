from __future__ import annotations

from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "Frontend" / "static" / "img"
LIGHT_JPEG = OUTPUT_DIR / "unit-logo-light.jpeg"
DARK_JPEG = OUTPUT_DIR / "unit-logo-dark.jpeg"
LIGHT_LOGO = OUTPUT_DIR / "unit-logo-light.png"
DARK_LOGO = OUTPUT_DIR / "unit-logo-dark.png"
LOGO_COLORS = (
    (49, 94, 162),
    (134, 204, 240),
    (31, 42, 70),
)
DARK_TEXT_COLOR = (235, 242, 250)


def remove_solid_background(source: Path, destination: Path) -> None:
    with Image.open(source) as original:
        image = original.convert("RGB")

    corners = (
        image.getpixel((0, 0)),
        image.getpixel((image.width - 1, 0)),
        image.getpixel((0, image.height - 1)),
        image.getpixel((image.width - 1, image.height - 1)),
    )
    background = tuple(
        round(sum(pixel[channel] for pixel in corners) / len(corners))
        for channel in range(3)
    )
    output = Image.new("RGBA", image.size)
    output_pixels = []

    for pixel in image.getdata():
        best_color = LOGO_COLORS[0]
        best_alpha = 0.0
        best_error = float("inf")
        for foreground in LOGO_COLORS:
            foreground_delta = tuple(
                foreground[channel] - background[channel]
                for channel in range(3)
            )
            denominator = sum(value * value for value in foreground_delta)
            alpha = max(
                0.0,
                min(
                    1.0,
                    sum(
                        (pixel[channel] - background[channel])
                        * foreground_delta[channel]
                        for channel in range(3)
                    )
                    / denominator,
                ),
            )
            reconstructed = tuple(
                background[channel]
                + alpha * foreground_delta[channel]
                for channel in range(3)
            )
            error = sum(
                (pixel[channel] - reconstructed[channel]) ** 2
                for channel in range(3)
            )
            if error < best_error:
                best_color = foreground
                best_alpha = alpha
                best_error = error

        alpha_byte = round(best_alpha * 255)
        if alpha_byte < 10:
            output_pixels.append((0, 0, 0, 0))
        else:
            output_pixels.append((*best_color, alpha_byte))

    output.putdata(output_pixels)
    output.save(destination, format="PNG", optimize=True)


def improve_dark_logo_text(path: Path) -> None:
    with Image.open(path) as original:
        image = original.convert("RGBA")

    text_top = int(image.height * 0.72)
    pixels = image.load()
    for y in range(text_top, image.height):
        for x in range(image.width):
            red, green, blue, alpha = pixels[x, y]
            if alpha:
                pixels[x, y] = (*DARK_TEXT_COLOR, alpha)

    image.save(path, format="PNG", optimize=True)


def render_icon(source: Path, size: int) -> Image.Image:
    with Image.open(source) as original:
        image = original.convert("RGBA")
    width, height = image.size
    mark_height = int(height * 0.72)
    crop_size = min(width, mark_height)
    left = max(0, (width - crop_size) // 2)
    top = max(0, (mark_height - crop_size) // 2)
    mark = image.crop((left, top, left + crop_size, top + crop_size))
    return mark.resize((size, size), Image.Resampling.LANCZOS)


def save_icon_set(source: Path, prefix: str = "") -> None:
    for size, filename in (
        (16, f"favicon-{prefix}16x16.png"),
        (32, f"favicon-{prefix}32x32.png"),
    ):
        render_icon(source, size).save(OUTPUT_DIR / filename, format="PNG", optimize=True)

    ico_name = f"favicon-{prefix.rstrip('-')}.ico" if prefix else "favicon.ico"
    render_icon(source, 256).save(
        OUTPUT_DIR / ico_name,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    remove_solid_background(LIGHT_JPEG, LIGHT_LOGO)
    remove_solid_background(DARK_JPEG, DARK_LOGO)
    improve_dark_logo_text(DARK_LOGO)
    save_icon_set(LIGHT_LOGO)
    save_icon_set(DARK_LOGO, "dark-")

    for source, size, filename in (
        (LIGHT_LOGO, 512, "unit-icon-light.png"),
        (DARK_LOGO, 512, "unit-icon-dark.png"),
        (LIGHT_LOGO, 180, "apple-touch-icon.png"),
        (LIGHT_LOGO, 192, "atlas-icon-192.png"),
        (LIGHT_LOGO, 512, "atlas-icon-512.png"),
        (DARK_LOGO, 192, "atlas-icon-dark-192.png"),
        (DARK_LOGO, 512, "atlas-icon-dark-512.png"),
    ):
        render_icon(source, size).save(OUTPUT_DIR / filename, format="PNG", optimize=True)
    print(f"Unit-logo favicons generated in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
