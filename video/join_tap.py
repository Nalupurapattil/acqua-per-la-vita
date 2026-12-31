"""Completes the tap pictures that were rendered only around the water.

They are laid over the last full picture, so every file shows the whole scene.
Needs Pillow. Files that are already complete are left alone.

Usage:
    python3 video/join_tap.py FOLDER
"""
import glob
import os
import sys

from PIL import Image


def main():
    """Goes through the folder in order; full pictures become the background."""
    background = None
    joined = 0
    for path in sorted(glob.glob(os.path.join(sys.argv[1], '*.png'))):
        picture = Image.open(path)
        if picture.mode != 'RGBA' or picture.getextrema()[3][0] == 255:
            background = picture.convert('RGBA')
            continue
        if background is None:
            sys.exit(f'{path}: no full picture before it')
        Image.alpha_composite(background, picture).convert('RGB').save(path)
        joined += 1
    print(f'{joined} pictures joined')


if __name__ == '__main__':
    main()
