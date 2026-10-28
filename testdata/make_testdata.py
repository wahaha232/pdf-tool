"""產生測試用 PDF；不含任何真實文件。"""

import os
import random
import struct
import zlib

import pikepdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = A4


def _text_pdf(path, pages=3):
    pdf = canvas.Canvas(path, pagesize=PAGE)
    for index in range(pages):
        pdf.setFont("Helvetica", 14)
        pdf.drawString(72, 770, f"PDF tool sample page {index + 1}")
        pdf.setFont("Helvetica", 10)
        for line in range(24):
            pdf.drawString(
                72,
                740 - line * 16,
                "Lorem ipsum dolor sit amet, consectetur adipiscing elit. "
                "Sample content for testing compression.",
            )
        pdf.showPage()
    pdf.save()


def _noise_png(path, width=900, height=1200, seed=20261028):
    rnd = random.Random(seed)
    rows = []
    for _ in range(height):
        row = bytearray([0])
        for _ in range(width):
            row += bytes((rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        fh.write(chunk(b"IHDR", header))
        fh.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        fh.write(chunk(b"IEND", b""))


def _image_pdf(path, png_path):
    pdf = canvas.Canvas(path, pagesize=PAGE)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 780, "Image heavy sample")
    pdf.drawImage(
        png_path, 40, 60, width=PAGE[0] - 80, height=PAGE[1] - 200, preserveAspectRatio=True
    )
    pdf.showPage()
    pdf.save()


def _encrypt(src, dst, *, user="", owner="owner-secret", r=4, aes=False):
    with pikepdf.open(src) as pdf:
        pdf.save(
            dst,
            encryption=pikepdf.Encryption(
                owner=owner,
                user=user,
                R=r,
                aes=aes,
                metadata=aes,
                allow=pikepdf.Permissions(extract=False),
            ),
        )


def generate():
    plain = os.path.join(HERE, "plain.pdf")
    _text_pdf(plain)
    _encrypt(plain, os.path.join(HERE, "copy_locked_rc4.pdf"), r=4, aes=False)
    _encrypt(plain, os.path.join(HERE, "copy_locked_aes256.pdf"), r=6, aes=True)
    _encrypt(
        plain, os.path.join(HERE, "user_pw.pdf"), user="open123", r=6, aes=True
    )
    signed = os.path.join(HERE, "signed_like.pdf")
    with open(plain, "rb") as src, open(signed, "wb") as dst:
        dst.write(src.read())
        dst.write(b"\n% /ByteRange 0 1000 2000 3000\n")
    png = os.path.join(HERE, "image_heavy.png")
    _noise_png(png)
    _image_pdf(os.path.join(HERE, "image_heavy.pdf"), png)
    print(f"測試檔已產生於 {HERE}")


if __name__ == "__main__":
    generate()
