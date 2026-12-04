"""Build synthetic, scanned-looking faxes (image-only PDFs) for the acceptance check. All data is made up.

    python scripts/make_sample_fax.py no-npi samples/referral-fax-no-npi.pdf
        2 pages: patient on page 1, ordering physician on page 2 with NO NPI printed, and a referring
        physician's valid NPI on page 1 as a decoy. Expect the NPI to stay empty.
    python scripts/make_sample_fax.py complete samples/order-fax-complete.pdf
        1 page, every field clearly printed, valid NPI in the prescriber block. Expect status "ready".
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


def page(lines, n, total):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    d.text((90, 40), f"FROM: NORTHSIDE FAMILY CLINIC FAX 555-0142      12/02/2026 09:14   P.{n}/{total}", font=font(20))
    y = 130
    for text, size in lines:
        d.text((110, y), text, font=font(size), fill=0)
        y += int(size * 1.9)
    img = img.rotate(0.8, fillcolor=255, expand=False)
    px = img.load()
    for _ in range(9000):  # fax speckle
        px[random.randrange(W), random.randrange(H)] = random.choice((0, 90, 160))
    return img.filter(ImageFilter.GaussianBlur(0.6)).convert("1").convert("L")


def no_npi():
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
    ], 1, 2)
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
    ], 2, 2)
    return [p1, p2]


def complete():
    return [page([
        ("STANDARD WRITTEN ORDER - DME", 34),
        ("", 20),
        ("Patient First Name: Tomas", 26),
        ("Patient Last Name: Reyes", 26),
        ("Patient DOB: 03/22/1964", 26),
        ("", 20),
        ("PRESCRIBER", 28),
        ("Name: Priya Natarajan, MD", 26),
        ("NPI: 1679576722", 26),
        ("", 20),
        ("Item: Hospital bed, semi-electric (E0260), qty 1", 24),
        ("Diagnosis: G35 Multiple sclerosis", 24),
        ("", 20),
        ("Signature: P. Natarajan          Order date: 11/30/2026", 26),
    ], 1, 1)]


kind, out = sys.argv[1], Path(sys.argv[2])
pages = {"no-npi": no_npi, "complete": complete}[kind]()
pages[0].save(out, save_all=True, append_images=pages[1:], resolution=150)
print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
