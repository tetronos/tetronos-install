"""Put the pictures of a folder on one sheet. usage: sheet.py DIR OUT.png"""
import glob, sys
from PIL import Image, ImageDraw
f = sorted(glob.glob(sys.argv[1] + "/[0-9][0-9]-*.png")); W, H, C = 640, 480, 3
s = Image.new("RGB", (W * C, (H + 18) * -(-len(f) // C)), (60, 60, 60)); d = ImageDraw.Draw(s)
for i, p in enumerate(f): X, Y = i % C * W, i // C * (H + 18); d.text((X + 5, Y + 3), p.split("/")[-1], fill=(255, 255, 0)); s.paste(Image.open(p).convert("RGB").resize((W, H)), (X, Y + 18))
s.save(sys.argv[2])
