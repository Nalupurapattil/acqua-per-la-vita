"""Plans a website film: which picture is on screen at every moment.

Two films come from the same pictures: "well" (git tag v2-well-film) shows
everything from the drilling to the tap, "tank" (on the site) only the tower:
building it, filling the tanks and the running tap. A film follows one smooth
speed curve along the Blender timeline. It slows where the camera travels far
and where a step has something to read, but never stops. Writes the plan for
MakeFilm.swift and the timing file with which the page places its labels.

Usage:
    python3 video/plan_film.py PICTURES TAP_PICTURES LABELS.json PLAN.txt TIMING.json [well|tank]
"""
import ast
import bisect
import functools
import json
import math
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES_PER_SECOND = 60
# Samples per second in the timing file; the page fills in the rest.
TIMING_RATE = 20
# The tap sequence takes over from picture 458, see blender/render_tap.py.
TAP_FROM_PICTURE, LAST_PICTURE = 458, 474
# Preferred speed of the well film, in timeline frames per second: (timeline frame, speed).
WELL_SPEEDS = ((0, 3.5), (3, 3.5), (16, 3.2), (27, 4.0), (35, 8.0), (62, 8.0), (72, 7.0), (86, 7.5), (108, 8.5), (160, 8.0), (170, 6.0), (184, 6.0))
# The tank film gives the filling of the tanks more time.
TANK_SPEEDS = ((38, 5.0), (58, 5.5), (62, 7.0), (72, 6.5), (86, 7.0), (106, 7.0), (150, 5.0), (156, 3.6), (170, 3.6), (174, 5.0))
# steps: first picture of each step of the story.
# parts: stretches of pictures that are played; the film dissolves from one to the next.
#        In the well film the drill is pulled out within three pictures, which looks like
#        a cut, so it dissolves from the deepest point to the open hole.
# ease: seconds in which the picture slows down before a dissolve and speeds up after it.
FILMS = {
    'well': {'steps': (0, 95, 192, 236, 431), 'parts': ((0, 58), (68, TAP_FROM_PICTURE)),
             'speeds': WELL_SPEEDS, 'dissolve': 0.6, 'ease': 0.0},
    'tank': {'steps': (140, 192, 236, 421, 450), 'parts': ((140, 272), (420, TAP_FROM_PICTURE)),
             'speeds': TANK_SPEEDS, 'dissolve': 0.9, 'ease': 0.7},
}
# Slowest share of the normal speed next to a dissolve.
EASED_SPEED = 0.15
# Moments to look at: (timeline frame, speed there, timeline frames around it).
SLOW_MOMENTS = ((28, 1.3, 1.6), (64.5, 1.6, 2.6), (87.5, 1.7, 2.2))
# Fastest travel that is still comfortable to watch, in picture heights per second.
CALM_SPEED = 1.15
# Timeline frames over which a change of speed is spread.
SPEED_BLUR = 1.5
# Pictures compared to recognise a movement that was measured too small.
CHECKED_NEIGHBOURS = 4
TAP_RATE, TAP_ARRIVAL_SECONDS, TAP_SHOWN_SECONDS, TAP_PICTURES = 30, 3.0, 5.0, 234


def picture_times():
    """Timeline position of every picture, from the ranges in blender/animation.py."""
    with open(os.path.join(HERE, '..', 'blender', 'animation.py'), encoding='utf-8') as file:
        source = file.read()
    ranges = ast.literal_eval(re.search(r'^FINE_RANGES = (\(.*?\)\))$', source, re.S | re.M).group(1))
    end = int(re.search(r'^LAST_FRAME = (\d+)$', source, re.M).group(1))
    times = []
    for frame in range(end):
        steps = next((n for start, stop, n in ranges if start <= frame < stop), 1)
        times += [frame + step / steps for step in range(steps)]
    return times + [end]


@functools.lru_cache
def stops_in(folder, last):
    """Numbers of all pictures up to the last one, with those rendered in between, such as 142.25."""
    extra = [float(name[:-4]) for name in os.listdir(folder) if re.fullmatch(r'\d+\.\d+\.png', name)]
    return sorted([*range(last + 1), *(number for number in extra if number < last)])


def picture_file(folder, number):
    """Path of a picture, named as in blender/animation.py."""
    return f'{folder}/{number:03d}.png' if isinstance(number, int) else f'{folder}/{number:06.2f}.png'


def between(table, x):
    """Straight line through a table of (x, y) pairs."""
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


def speed_curve(times, moves, speeds):
    """Returns the speed, in timeline frames per second, at any timeline position."""
    wanted = []
    for index, move in enumerate(moves):
        # Repeating rock can fool the measurement into seeing no movement at all.
        near = moves[max(0, index - CHECKED_NEIGHBOURS):index + CHECKED_NEIGHBOURS + 1]
        travel = max(move, statistics.median(near)) / (times[index + 1] - times[index])
        wanted.append(min(between(speeds, times[index]), CALM_SPEED / max(travel, 1e-6)))

    grid = []
    for tenth in range(int(times[-1] * 10) + 1):
        at = tenth / 10
        total = weights = 0.0
        for index, speed in enumerate(wanted):
            if abs(times[index] - at) < 3 * SPEED_BLUR:
                # Weighted by timeline length, as some stretches have more pictures.
                weight = math.exp(-((times[index] - at) / SPEED_BLUR) ** 2) * (times[index + 1] - times[index])
                total += weight / speed
                weights += weight
        speed = weights / total
        for moment, slow, width in SLOW_MOMENTS:
            nearness = math.exp(-((at - moment) / width) ** 2)
            speed = 1 / ((1 - nearness) / speed + nearness / min(slow, speed))
        grid.append((at, speed))
    return lambda at: between(grid[max(0, int(at * 10) - 1):int(at * 10) + 3], at)


def main():
    """Writes the plan and the timing file."""
    pictures, tap, labels, plan_path, timing_path = sys.argv[1:6]
    film = FILMS[sys.argv[6] if len(sys.argv) > 6 else 'well']
    plan, positions = [], []

    def add(folder, position, last, shown, into='', amount=0.0):
        stops = stops_in(folder, last)
        first = max(bisect.bisect_right(stops, position) - 1, 0)
        second = min(first + 1, len(stops) - 1)
        phase = (position - stops[first]) / (stops[second] - stops[first]) if second > first else 0.0
        plan.append((picture_file(folder, stops[first]), picture_file(folder, stops[second]), phase, into, amount))
        positions.append(shown)

    times = picture_times()
    with open(os.path.join(HERE, 'motion.json'), encoding='utf-8') as file:
        speed_at = speed_curve(times, json.load(file), film['speeds'])

    def play(first, last, ease_in, ease_out):
        """Adds every video frame between two pictures."""
        now = times[first]
        while now < times[last]:
            index = bisect.bisect_right(times, now) - 1
            position = index + (now - times[index]) / (times[index + 1] - times[index])
            add(pictures, position, LAST_PICTURE, position)
            speed = speed_at(now)
            eased = 1.0
            # Half the easing time's distance, as the speed falls about evenly to almost zero.
            reach = speed * film['ease'] / 2
            if ease_in and reach:
                eased = min(eased, math.sqrt((now - times[first]) / reach))
            if ease_out and reach:
                eased = min(eased, math.sqrt((times[last] - now) / reach))
            now += speed * max(eased, EASED_SPEED) / FRAMES_PER_SECOND

    parts = film['parts']
    dissolve_frames = round(film['dissolve'] * FRAMES_PER_SECOND)
    for number, (first, last) in enumerate(parts):
        play(first, last, ease_in=number > 0, ease_out=number + 1 < len(parts))
        if number + 1 == len(parts):
            break
        following = parts[number + 1][0]
        for frame in range(dissolve_frames):
            way = (frame + 1) / (dissolve_frames + 1)
            amount = way * way * (3 - 2 * way)
            add(pictures, last, LAST_PICTURE, last if way < 0.5 else following, f'{pictures}/{following:03d}.png', amount)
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
        'starts': [round(next(i for i, p in enumerate(positions) if p >= first) / FRAMES_PER_SECOND, 3) for first in film['steps']],
        'rate': TIMING_RATE,
        'pictures': [round(p, 2) for p in positions[::FRAMES_PER_SECOND // TIMING_RATE]],
        'points': points,
    }
    with open(timing_path, 'w', encoding='utf-8') as file:
        json.dump(timing, file, separators=(',', ':'))
    print(timing['duration'], timing['starts'])


if __name__ == '__main__':
    main()
