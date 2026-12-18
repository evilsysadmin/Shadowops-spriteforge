from io import BytesIO
import unittest

from PIL import Image, ImageDraw
from image_export import export_webp

def encode(image):
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()

def decode(data):
    with Image.open(BytesIO(data)) as image:
        return image.convert("RGBA")

class ExportTest(unittest.TestCase):
    def test_exact_canvas_and_no_distortion(self):
        image = Image.new("RGBA", (200, 200))
        ImageDraw.Draw(image).rectangle((10, 30, 109, 79), fill=(40, 80, 120, 255))
        original = encode(image)
        out = decode(export_webp(original, 80, 80, margin=0))
        self.assertEqual(out.size, (80, 80))
        self.assertEqual(out.getchannel("A").getbbox(), (0, 20, 80, 60))
        self.assertEqual(decode(original).size, (200, 200))

    def test_flat_background_and_flip(self):
        image = Image.new("RGB", (120, 80), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 20, 49, 59), fill="red")
        draw.rectangle((50, 20, 99, 59), fill="blue")
        out = decode(export_webp(encode(image), 100, 60, flip=True, tolerance=10, margin=0))
        self.assertEqual(out.getchannel("A").getbbox(), (10, 10, 90, 50))
        self.assertGreater(out.getpixel((20, 30))[2], 200)
        self.assertGreater(out.getpixel((80, 30))[0], 200)
        self.assertEqual(out.getpixel((0, 0))[3], 0)

    def test_enclosed_background_is_not_erased(self):
        image = Image.new("RGB", (100, 100), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 10, 89, 89), fill="black")
        draw.rectangle((30, 30, 69, 69), fill="white")
        out = decode(export_webp(encode(image), 80, 80, tolerance=10, margin=0))
        self.assertEqual(out.getpixel((40, 40))[3], 255)

    def test_invalid_export(self):
        white = encode(Image.new("RGB", (64, 64), "white"))
        with self.assertRaises(ValueError):
            export_webp(white, 64, 64, tolerance=10)
        with self.assertRaises(ValueError):
            export_webp(white, 32, 32, margin=16)
        with self.assertRaises(ValueError):
            export_webp(white, 4096, 32)

if __name__ == "__main__":
    unittest.main()
