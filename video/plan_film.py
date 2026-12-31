"""Plans the website film: which picture is on screen at every moment.

Each step of the story slows down at its end and rests, so that its text can be
read. The pace follows motion.json: calm where the camera travels far, brisker
where little happens. Writes the plan for MakeFilm.swift and the timing file with
which the page places its labels.

Usage:
    python3 video/plan_film.py PICTURES TAP_PICTURES LABELS.json PLAN.txt TIMING.json
"""
import json
import math
import os
import sys

FRAMES_PER_SECOND = 60
# Samples per second in the timing file; the page fills in the rest.
TIMING_RATE = 20
# (first picture, last picture, shortest time per picture, seconds resting)
STEPS = (
    (0, 95, 0.045, 1.5),
    (95, 192, 0.072, 2.2),
    (192, 236, 0.088, 1.4),
    (236, 431, 0.056, 0.3),
)
# Fastest travel that is still comfortable to watch, in picture heights per second.
CALM_SPEED = 0.75
# Pictures over which a change of pace is spread.
PACE_BLUR = 4
# The tap sequence takes over from picture 458, see blender/render_tap.py.
LAST_STEP_START, TAP_FROM_PICTURE, LAST_PICTURE = 431, 458, 474
TAP_RATE, TAP_ARRIVAL_SECONDS, TAP_SHOWN_SECONDS, TAP_PICTURES = 30, 3.0, 6.0, 234
# Pace at which the tap sequence begins, so the change cannot be seen.
APPROACH_PICTURE_SECONDS = 1 / 12
RAMP_SECONDS = 1.0


def pace(first, last, shortest, moves):
    """Seconds each picture of a step stays, evened out over its neighbours."""
    wanted = [max(shortest, move / CALM_SPEED) for move in moves[first:last]]
    evened = []
    for index in range(len(wanted)):
        shares = [(math.exp(-((other - index) / PACE_BLUR) ** 2), wanted[other]) for other in range(len(wanted))]
        evened.append(sum(share * value for share, value in shares) / sum(share for share, _ in shares))
    return evened


def eased(seconds, story, ramp_out):
    """Story time after some seconds: speeds up, runs evenly, slows down."""
    total = story + RAMP_SECONDS / 2 + ramp_out / 2
    if seconds >= total:
        return story
    if seconds < RAMP_SECONDS:
        return seconds * seconds / (2 * RAMP_SECONDS)
    if ramp_out and seconds > total - ramp_out:
        return story - (total - seconds) ** 2 / (2 * ramp_out)
    return seconds - RAMP_SECONDS / 2


def walk(first, stays, ramp_out=RAMP_SECONDS):
    """Lists the picture position of every video frame while a step moves."""
    story = sum(stays)
    frames = round((story + RAMP_SECONDS / 2 + ramp_out / 2) * FRAMES_PER_SECOND)
    positions, index, passed = [], 0, 0.0
    for frame in range(frames):
        now = eased(frame / FRAMES_PER_SECOND, story, ramp_out)
        while index < len(stays) - 1 and passed + stays[index] <= now:
            passed += stays[index]
            index += 1
        positions.append(first + index + min(1.0, (now - passed) / stays[index]))
    return positions


def main():
    """Writes the plan and the timing file."""
    pictures, tap, labels, plan_path, timing_path = sys.argv[1:]
    plan, positions, starts = [], [], []

    def add(folder, position, last, shown):
        first = min(int(position), last)
        second = min(first + 1, last)
        plan.append([f'{folder}/{first:03d}.png', f'{folder}/{second:03d}.png', position - first if second > first else 0.0, '', 0.0])
        positions.append(shown)

    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'motion.json'), encoding='utf-8') as file:
        moves = json.load(file)
    for first, last, shortest, resting in STEPS:
        starts.append(len(plan) / FRAMES_PER_SECOND)
        for position in walk(first, pace(first, last, shortest, moves)):
            add(pictures, position, LAST_PICTURE, position)
        for _ in range(round(resting * FRAMES_PER_SECOND)):
            add(pictures, last, LAST_PICTURE, last)
    starts.append(len(plan) / FRAMES_PER_SECOND)
    approach = [APPROACH_PICTURE_SECONDS] * (TAP_FROM_PICTURE - LAST_STEP_START)
    for position in walk(LAST_STEP_START, approach, ramp_out=0):
        add(pictures, position, LAST_PICTURE, position)
    for frame in range(round(TAP_SHOWN_SECONDS * FRAMES_PER_SECOND)):
        seconds = frame / FRAMES_PER_SECOND
        way = 1 - (1 - min(seconds / TAP_ARRIVAL_SECONDS, 1)) ** 2
        add(tap, seconds * TAP_RATE, TAP_PICTURES - 1, TAP_FROM_PICTURE + (LAST_PICTURE - TAP_FROM_PICTURE) * way)

    with open(plan_path, 'w', encoding='utf-8') as file:
        file.writelines(f'{a}\t{b}\t{phase:.4f}\t{into}\t{amount:.4f}\n' for a, b, phase, into, amount in plan)
    with open(labels, encoding='utf-8') as file:
        points = json.load(file)
    timing = {
        'duration': round(len(plan) / FRAMES_PER_SECOND, 3),
        'starts': [round(start, 3) for start in starts],
        'rate': TIMING_RATE,
        'pictures': [round(p, 2) for p in positions[::FRAMES_PER_SECOND // TIMING_RATE]],
        'points': points,
    }
    with open(timing_path, 'w', encoding='utf-8') as file:
        json.dump(timing, file, separators=(',', ':'))
    print(timing['duration'], timing['starts'])


if __name__ == '__main__':
    main()
