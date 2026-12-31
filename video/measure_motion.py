"""Measures how far the picture travels between neighbouring renders.

The result, in picture heights, lets plan_film.py slow down where the camera
rushes and move on where little happens. Needs Pillow; run it again only when
the camera path changes.

Usage:
    python3 video/measure_motion.py TALL_PICTURES video/motion.json
"""
import glob
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from PIL import Image

COLUMNS, ROWS = 60, 270
# Largest travel that is looked for, in rows of the reduced picture.
REACH = 60


def reduced(path):
    """Loads a picture as rows of grey values, small enough to compare quickly."""
    values = Image.open(path).convert('L').resize((COLUMNS, ROWS)).tobytes()
    return [values[row * COLUMNS:(row + 1) * COLUMNS] for row in range(ROWS)]


def travel(paths):
    """Finds the vertical shift that makes the second picture match the first."""
    before, after = (reduced(path) for path in paths)
    best_error, best_shift = None, 0
    for shift in range(-REACH, REACH + 1):
        rows = range(max(0, shift), min(ROWS, ROWS + shift), 3)
        error = sum(abs(before[row - shift][c] - after[row][c]) for row in rows for c in range(0, COLUMNS, 3)) / len(rows)
        if best_error is None or error < best_error:
            best_error, best_shift = error, shift
    return round(abs(best_shift) / ROWS, 4)


def main():
    """Compares every picture with the next one."""
    paths = sorted(glob.glob(os.path.join(sys.argv[1], '*.png')))
    with ProcessPoolExecutor(4) as pool:
        moves = list(pool.map(travel, zip(paths, paths[1:]), chunksize=20))
    with open(sys.argv[2], 'w', encoding='utf-8') as file:
        json.dump(moves, file)
    print(len(moves), max(moves))


if __name__ == '__main__':
    main()
