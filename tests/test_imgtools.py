import os
import random
import tempfile
import threading
import unittest

import pikepdf
from PIL import Image, ImageDraw
from support import PROJECT  # noqa: F401

from pdftool.imgtools import (
    ImageToolError,
    compress_image,
    convert_image,
    estimate_jpeg_quality,
    format_of,
    images_to_pdf,
    is_image_file,
    open_image,
)
from pdftool.pdfops import OperationCancelled, SameFileError


def photo(size=(1200, 900), seed=1):
    """像照片的影像：漸層加上細小雜訊（純色圖壓縮效果不真實）。"""
    rnd = random.Random(seed)
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(size[1]):
        draw.line([(0, y), (size[0], y)], fill=(y * 255 // size[1], 120, 255 - y * 255 // size[1]))
    pixels = image.load()
    for _ in range(size[0] * size[1] // 20):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        r, g, b = pixels[x, y]
        pixels[x, y] = (min(255, r + 40), g, max(0, b - 40))
    draw.ellipse((200, 150, 700, 650), fill=(250, 220, 40))
    return image


class ImageToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def path(self, name):
        return os.path.join(self.dir, name)

    def save(self, image, name, **options):
        path = self.path(name)
        image.save(path, **options)
        return path

    def test_detect_formats(self):
        self.assertTrue(is_image_file("A.JPEG"))
        self.assertFalse(is_image_file("a.pdf"))
        self.assertEqual(format_of("x.tiff"), "tiff")
        self.assertEqual(format_of("x.jpeg"), "jpg")

    def test_compress_jpg_levels_get_smaller(self):
        src = self.save(photo(), "p.jpg", quality=97)
        sizes = {}
        for level in ("low", "recommended", "extreme"):
            result = compress_image(src, self.path(f"out_{level}.jpg"), level)
            self.assertTrue(result["ok"], result["message"])
            sizes[level] = os.path.getsize(result["output"])
        self.assertLess(sizes["extreme"], sizes["recommended"])
        self.assertLess(sizes["recommended"], sizes["low"])
        self.assertLess(sizes["low"], os.path.getsize(src))

    def test_compress_keeps_exif(self):
        image = photo()
        exif = image.getexif()
        exif[0x0132] = "2026:11:03 10:00:00"  # DateTime
        src = self.save(image, "exif.jpg", quality=97, exif=exif.tobytes())
        out = compress_image(src, self.path("exif_out.jpg"), "recommended")["output"]
        with Image.open(out) as result:
            self.assertEqual(result.getexif().get(0x0132), "2026:11:03 10:00:00")

    def test_already_small_jpg_kept(self):
        # 品質 40 的 JPG 再用 60～90 壓一次沒有意義，只會多損失畫質
        src = self.save(photo((300, 200)), "small.jpg", quality=40)
        for level in ("low", "recommended", "extreme"):
            dst = self.path(f"small_{level}.jpg")
            result = compress_image(src, dst, level)
            self.assertTrue(result["unchanged"], result["message"])
            self.assertIn("約 40", result["message"])
            self.assertFalse(os.path.exists(dst))

    def test_estimate_jpeg_quality(self):
        for quality in (30, 60, 75, 90):
            src = self.save(photo((200, 150)), f"q{quality}.jpg", quality=quality)
            self.assertAlmostEqual(estimate_jpeg_quality(src), quality, delta=2)
        self.assertIsNone(estimate_jpeg_quality(self.save(photo((50, 50)), "x.png")))

    def test_png_reduces_colors_and_keeps_alpha(self):
        image = photo().convert("RGBA")
        image.putalpha(Image.linear_gradient("L").resize(image.size))
        src = self.save(image, "alpha.png")
        result = compress_image(src, self.path("alpha_out.png"), "extreme")
        self.assertTrue(result["ok"])
        with Image.open(result["output"]) as out:
            self.assertEqual(out.mode, "P")
            self.assertIn("transparency", out.info)
        self.assertLess(result["after"], result["before"])

    def test_png_low_is_lossless(self):
        src = self.save(photo((400, 300)), "lossless.png", compress_level=0)
        result = compress_image(src, self.path("lossless_out.png"), "low")
        with Image.open(src) as a, Image.open(result["output"]) as b:
            self.assertEqual(list(a.getdata()), list(b.convert("RGB").getdata()))

    def test_compress_with_format_change(self):
        src = self.save(photo(), "photo.png")
        result = compress_image(src, self.path("photo_out.webp"), "recommended", target="webp")
        self.assertTrue(result["ok"])
        self.assertIn("WebP", result["message"])
        with Image.open(result["output"]) as out:
            self.assertEqual(out.format, "WEBP")

    def test_bmp_same_format_becomes_jpg(self):
        src = self.save(photo((400, 300)), "scan.bmp")
        result = compress_image(src, self.path("scan_out.jpg"), "recommended")
        self.assertEqual(result["format"], "jpg")

    def test_convert_png_with_alpha_to_jpg_fills_white(self):
        image = Image.new("RGBA", (50, 50), (255, 0, 0, 0))
        src = self.save(image, "clear.png")
        result = convert_image(src, self.path("clear.jpg"), "jpg")
        with Image.open(result["output"]) as out:
            self.assertEqual(out.mode, "RGB")
            r, g, b = out.getpixel((25, 25))
            self.assertTrue(r > 240 and g > 240 and b > 240)

    def test_convert_to_all_targets(self):
        src = self.save(photo((300, 200)), "all.jpg", quality=90)
        for target, fmt in (("png", "PNG"), ("webp", "WEBP"), ("bmp", "BMP"), ("tiff", "TIFF")):
            out = convert_image(src, self.path(f"all.{target}"), target)["output"]
            with Image.open(out) as image:
                self.assertEqual(image.format, fmt)
        pdf_path = convert_image(src, self.path("all.pdf"), "pdf")["output"]
        with pikepdf.open(pdf_path) as pdf:
            self.assertEqual(len(pdf.pages), 1)

    def test_images_to_one_pdf_in_order(self):
        sources = [self.save(photo((300 + i * 100, 200), seed=i), f"s{i}.jpg", quality=85) for i in range(3)]
        seen = []
        pages = images_to_pdf(sources, self.path("book.pdf"), progress=lambda d, t: seen.append((d, t)))
        self.assertEqual(pages, 3)
        self.assertEqual(seen[-1], (3, 3))
        with pikepdf.open(self.path("book.pdf")) as pdf:
            widths = [float(p.mediabox[2]) for p in pdf.pages]
        self.assertEqual(widths, sorted(widths))  # 依清單順序（寬度遞增）

    def test_images_to_pdf_cancel(self):
        src = self.save(photo((200, 200)), "c.jpg")
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(OperationCancelled):
            images_to_pdf([src], self.path("c.pdf"), cancel_event=cancel)
        self.assertFalse(os.path.exists(self.path("c.pdf")))

    def test_invalid_inputs(self):
        empty = self.path("empty.jpg")
        open(empty, "wb").close()
        with self.assertRaisesRegex(ImageToolError, "空的"):
            open_image(empty)
        text = self.path("text.png")
        with open(text, "w") as fh:
            fh.write("not an image")
        with self.assertRaises(ImageToolError):
            compress_image(text, self.path("t_out.png"), "recommended")
        frames = [photo((60, 60), seed=i) for i in range(2)]
        anim = self.path("anim.webp")
        frames[0].save(anim, save_all=True, append_images=frames[1:])
        with self.assertRaisesRegex(ImageToolError, "動畫"):
            convert_image(anim, self.path("anim.png"), "png")

    def test_same_file_refused(self):
        src = self.save(photo((100, 100)), "same.jpg")
        with self.assertRaises(SameFileError):
            compress_image(src, src, "recommended")
        with self.assertRaises(SameFileError):
            convert_image(src, src, "jpg")


if __name__ == "__main__":
    unittest.main()
