"""Build a synthetic, scanned-looking 2-page fax (image-only PDF) for the acceptance check.

Different layout from the supplied sample: patient on page 1, ordering physician on page 2 with NO NPI printed,
and a referring physician whose (valid) NPI is printed as a decoy. All names and numbers are made up.

    python scripts/make_sample_fax.py samples/referral-fax-no-npi.pdf
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1275, 1650  # US Letter at 150 dpi
random.seed(7)


def font(size):
    for name in ("cour.ttf", "DejaVuSansMono.ttf", "Courier New.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def page(lines, n):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    d.text((90, 40), f"FROM: NORTHSIDE FAMILY CLINIC FAX 555-0142      12/02/2026 09:14   P.{n}/2", font=font(20))
    y = 130
    for text, size in lines:
        d.text((110, y), text, font=font(size), fill=0)
        y += int(size * 1.9)
    img = img.rotate(0.8, fillcolor=255, expand=False)
    px = img.load()
    for _ in range(9000):  # fax speckle
        px[random.randrange(W), random.randrange(H)] = random.choice((0, 90, 160))
    return img.filter(ImageFilter.GaussianBlur(0.6)).convert("1").convert("L")


p1 = page([
    ("DURABLE MEDICAL EQUIPMENT REFERRAL", 34),
    ("", 20),
    ("Referred by: Dr. Samuel Patel, Internal Medicine", 26),
    ("Referring NPI: 1245319599", 26),
    ("", 20),
    ("PATIENT INFORMATION", 28),
    ("Name (Last, First): DELGADO, ROSA", 26),
    ("Date of Birth: July 4, 1957", 26),
    ("Phone: 555-0199", 26),
    ("", 20),
    ("Equipment requested: Standard manual wheelchair (K0001)", 24),
    ("Diagnosis: M17.11 Unilateral primary osteoarthritis, right knee", 24),
    ("Length of need: 12 months", 24),
], 1)
p2 = page([
    ("ORDER / PRESCRIPTION", 34),
    ("", 20),
    ("Ordering Physician: Helen Okafor, MD", 26),
    ("NPI: ____________________", 26),
    ("Clinic: Northside Family Clinic, 12 Elm St", 24),
    ("", 20),
    ("I certify the equipment above is medically necessary.", 24),
    ("", 20),
    ("Signature: H. Okafor            Date: 12/01/2026", 26),
], 2)

out = Path(sys.argv[1] if len(sys.argv) > 1 else "samples/referral-fax-no-npi.pdf")
p1.save(out, save_all=True, append_images=[p2], resolution=150)
print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
