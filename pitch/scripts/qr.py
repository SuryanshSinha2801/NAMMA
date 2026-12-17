"""The code on the last slide: reads VITE_TOUR_URL from .env.local, writes VITE_TOUR_QR beside it (the rows of the code, as hex).
Both stay out of git. Run it again after changing the address:   python scripts/qr.py"""
import re
from pathlib import Path

import cv2
import numpy as np

env = Path(__file__).resolve().parents[1] / '.env.local'; text = env.read_text('utf8')
url = re.search(r'^VITE_TOUR_URL=(.*)$', text, re.M)[1].strip().strip('"')
code = cv2.QRCodeEncoder.create().encode(url); dark = code < 128
ys, xs = np.where(dark); dark = dark[ys.min():ys.max() + 1, xs.min():xs.max() + 1]                      # without the white rim
big = np.kron(np.pad(dark, 4), np.ones((8, 8))) < 0.5
got = cv2.QRCodeDetector().detectAndDecode((big * 255).astype(np.uint8))[0]
if got != url: raise SystemExit('the code does not read back as the address')
rows = '.'.join('%x' % int(''.join('1' if v else '0' for v in r), 2) for r in dark)
env.write_text(re.sub(r'^VITE_TOUR_QR=.*\n?', '', text, flags=re.M).rstrip('\n') + f'\nVITE_TOUR_QR={rows}\n', 'utf8')
print(f'{dark.shape[0]} x {dark.shape[1]} squares, reads back as the address')
