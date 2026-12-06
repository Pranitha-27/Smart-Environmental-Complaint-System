"""
Generate a synthetic image training dataset for the 6 complaint classes.

WHY: a college project has no access to a labelled dataset of pollution
photos, but we still want to train and ship a REAL working classifier.
This script procedurally draws class-specific scenes (Pillow only - no
downloads, no copyright issues) with enough variety (backgrounds, noise,
rotation, crops) to train MobileNetV2 meaningfully.

IMPORTANT HONESTY NOTE: accuracy on THESE images is not field accuracy.
For real-world performance, replace with real photos (see
scripts/download_data.md) and re-run train_image_model.py.

Usage:  python scripts/generate_image_data.py [per_class=200]
"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "images"
SIZE = 224
SEED = 42


# ---------------------------------------------------------------- helpers
def noisy(img, amount=14):
    """Add mild pixel noise so the model doesn't memorise flat colours."""
    px = img.load()
    rnd = random.Random()
    for _ in range(SIZE * SIZE // 6):
        x, y = rnd.randrange(SIZE), rnd.randrange(SIZE)
        r, g, b = px[x, y]
        d = rnd.randint(-amount, amount)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)),
                    max(0, min(255, b + d)))
    return img


def finish(img):
    """Small random rotation + blur - cheap 'photo-like' variability."""
    angle = random.uniform(-6, 6)
    img = img.rotate(angle, resample=Image.BILINEAR, fillcolor=(90, 90, 90))
    if random.random() < 0.5:
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    return noisy(img)


def blob(draw, cx, cy, r, color, jag=0.4):
    """Irregular polygon that looks like a heap / patch."""
    pts = []
    for i in range(12):
        a = 2 * math.pi * i / 12
        rr = r * (1 - jag / 2 + random.random() * jag)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    draw.polygon(pts, fill=color)


# ------------------------------------------------- class scene generators
def scene_waste(d):
    d.rectangle([0, 0, SIZE, SIZE], fill=(112, 96, 74))          # dirt ground
    for _ in range(3):                                           # garbage heaps
        cx, cy = random.randint(50, 174), random.randint(100, 190)
        blob(d, cx, cy, random.randint(28, 46), (58, 52, 44))
    for _ in range(40):                                          # scattered trash
        x, y = random.randint(8, 200), random.randint(60, 210)
        col = random.choice([(180, 40, 40), (40, 90, 160), (230, 210, 60),
                             (235, 235, 235), (60, 140, 70)])
        d.rectangle([x, y, x + random.randint(4, 12), y + random.randint(3, 8)], fill=col)


def scene_water(d):
    d.rectangle([0, 0, SIZE, SIZE], fill=(36, 98, 116))          # water
    for _ in range(26):                                          # streaks
        y = random.randint(0, 220)
        d.line([0, y, SIZE, y + random.randint(-6, 6)],
               fill=(70, 140, 150), width=random.randint(2, 5))
    for _ in range(5):                                           # foam patches
        cx, cy = random.randint(20, 200), random.randint(20, 200)
        for _ in range(12):
            r = random.randint(4, 12)
            d.ellipse([cx - r, cy - r, cx + r, cy + r],
                      fill=(226, 240, 234, 230))
    for _ in range(3):                                           # oily rainbow film
        cx, cy = random.randint(30, 190), random.randint(30, 190)
        for i, col in enumerate([(200, 90, 160), (120, 200, 90), (240, 200, 80)]):
            d.arc([cx - 30 + i * 5, cy - 14 + i * 4, cx + 30 + i * 5, cy + 14 + i * 4],
                  0, 180, fill=col, width=3)


def scene_air(d):
    for y in range(SIZE):                                        # smoggy sky
        t = y / SIZE
        d.line([0, y, SIZE, y], fill=(int(150 - 40 * t), int(140 - 35 * t),
                                      int(135 - 30 * t)))
    for cx in (50, 150):                                         # chimney silhouettes
        d.rectangle([cx - 10, 150, cx + 10, SIZE], fill=(55, 52, 58))
        x, y = cx, 150
        for r in range(18, 62, 10):                              # smoke plumes
            d.ellipse([x - r + random.randint(-8, 8), y - r * 2,
                       x + r + random.randint(-8, 8), y], fill=(175, 172, 168))


def scene_noise(d):
    d.rectangle([0, 0, SIZE, SIZE], fill=(38, 42, 58))           # night street
    for i in range(6):                                           # buildings
        x0 = i * 38
        h = random.randint(70, 150)
        d.rectangle([x0, SIZE - h, x0 + 32, SIZE], fill=(24, 26, 36))
    cx, cy = 112, 90                                             # speaker + waves
    d.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=(20, 20, 24), outline=(240, 200, 60), width=4)
    for r in (38, 54, 70, 88):
        d.arc([cx - r, cy - r, cx + r, cy + r], -60, 60,
              fill=(250, 210, 70), width=5)
    for i in range(11):                                          # equalizer bars
        h = random.randint(14, 60)
        d.rectangle([10 + i * 19, SIZE - 10 - h, 24 + i * 19, SIZE - 10],
                    fill=(240, 90, 60))


def scene_sewage(d):
    d.rectangle([0, 0, SIZE, SIZE], fill=(70, 66, 52))           # wet ground
    blob(d, 112, 140, 78, (52, 48, 30))                          # murky pool
    d.rectangle([150, 30, 196, 110], fill=(120, 120, 124))       # outfall pipe
    d.ellipse([150, 100, 196, 130], fill=(35, 32, 24))
    for _ in range(30):                                          # bubbles / foam
        x, y = random.randint(50, 190), random.randint(90, 200)
        r = random.randint(2, 9)
        d.ellipse([x - r, y - r, x + r, y + r], outline=(210, 205, 180), width=2)


def scene_irrelevant(d):
    kind = random.choice(["sky", "street", "plain"])             # benign scenes
    if kind == "sky":
        for y in range(SIZE):
            t = y / SIZE
            d.line([0, y, SIZE, y], fill=(int(105 + 60 * t), int(165 + 40 * t), 235))
        d.ellipse([150, 24, 198, 72], fill=(255, 224, 130))      # sun
        for x in range(10, 200, 45):                             # clouds
            d.ellipse([x, random.randint(60, 100), x + 46, 130], fill=(245, 248, 252))
    elif kind == "street":
        d.rectangle([0, 120, SIZE, SIZE], fill=(126, 126, 128))    # road
        d.rectangle([0, 90, SIZE, 120], fill=(150, 176, 132))      # grass
        for x in range(6, SIZE, 40):                               # lane marks
            d.rectangle([x, 168, x + 18, 176], fill=(235, 235, 225))
        d.rectangle([20, 40, 74, 90], fill=(190, 178, 160))        # house
        d.polygon([(14, 40), (47, 16), (80, 40)], fill=(150, 60, 50))
    else:
        c = random.choice([(206, 214, 224), (224, 218, 206), (214, 224, 214)])
        d.rectangle([0, 0, SIZE, SIZE], fill=c)
        d.rectangle([30, 60, 194, 164], fill=tuple(min(255, v + 18) for v in c))


GENERATORS = {
    "Waste Dumping": scene_waste,
    "Water Pollution": scene_water,
    "Air Pollution": scene_air,
    "Noise Pollution": scene_noise,
    "Sewage Overflow": scene_sewage,
    "Irrelevant": scene_irrelevant,
}


def main():
    per_class = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    random.seed(SEED)
    for class_name, scene in GENERATORS.items():
        out_dir = OUT / class_name
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(per_class):
            img = Image.new("RGB", (SIZE, SIZE))
            d = ImageDraw.Draw(img)
            scene(d)
            img = finish(img)
            img.save(out_dir / f"synth_{i:04d}.jpg", quality=88)
        print(f"  {class_name}: {per_class} images")
    total = per_class * len(GENERATORS)
    print(f"Done - {total} images in {OUT}")


if __name__ == "__main__":
    main()
