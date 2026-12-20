"""Bounded, non-destructive image export, independent of the generation engine."""
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageOps

MAX_SOURCE_PIXELS = 4_194_304

def flat_background_alpha(image, tolerance):
    """Remove only matching, edge-connected background sampled at the top-left.
    Not a semantic segmentation model: interior holes or complex backgrounds
    may remain. Preview before using the exported asset.
    """
    rgb = image.convert("RGB")
    sample = rgb.getpixel((0, 0))
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, sample))
    r, g, b = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
        [255 if i <= tolerance else 0 for i in range(256)])
    padded = ImageOps.expand(mask, border=1, fill=255)
    ImageDraw.floodfill(padded, (0, 0), 128)
    keep = padded.crop((1, 1, image.width + 1, image.height + 1)).point(
        [0 if i == 128 else 255 for i in range(256)])
    return ImageChops.multiply(image.getchannel("A"), keep)

def export_image(data, width, height, *, flip=False, tolerance=0, margin=8, format='webp'):
    if format not in ('png', 'webp'):
        raise ValueError('Invalid output format')
    if not (32 <= width <= 2048 and 32 <= height <= 2048):
        raise ValueError("Invalid output dimensions")
    if not (0 <= tolerance <= 80 and 0 <= margin < min(width, height) / 2):
        raise ValueError("Invalid tolerance or margin")
    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as opened:
        if opened.width * opened.height > MAX_SOURCE_PIXELS:
            raise ValueError("Source exceeds pixel limit")
        image = ImageOps.exif_transpose(opened).convert("RGBA")
    if tolerance:
        image.putalpha(flat_background_alpha(image, tolerance))
    if flip:
        image = ImageOps.mirror(image)
    bounds = image.getchannel("A").getbbox()
    if not bounds:
        raise ValueError("No visible pixels remain; reduce background tolerance")
    image = image.crop(bounds)
    image.thumbnail((width - 2 * margin, height - 2 * margin), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (width, height))
    canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
    out = BytesIO()
    if format == "png":
        canvas.save(out, format="PNG")
    else:
        canvas.save(out, format="WEBP", quality=90, method=4)
    return out.getvalue()


def export_webp(data, width, height, **kwargs):
    return export_image(data, width, height, **kwargs)
