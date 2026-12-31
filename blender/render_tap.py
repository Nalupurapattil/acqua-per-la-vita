"""Renders the end of the film, the running tap, in real time.

The other scenes are filled in from few pictures, but falling water needs its
own picture for every moment. The camera first arrives at the tap, then stays
still; from there only the area around the water is rendered, on transparency.

Usage:
    Blender -b --factory-startup --python blender/render_tap.py -- --out FOLDER --size 1920x1080 [--shift -0.12]
"""
import argparse
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import animation  # noqa: E402
import build_scene  # noqa: E402
import tower  # noqa: E402

PICTURES_PER_SECOND = 30
ARRIVAL_SECONDS = 3.0
STILL_SECONDS = 4.8
# The film hands over to this sequence at this point of the timeline.
START_FRAME = 174
GRAVITY = 9.81
STREAM_SPEED = 1.2
# Area around the stream that contains every drop, in metres.
WET_REACH = 0.70
WET_HEIGHT = 0.95


def timeline_at(seconds):
    """Timeline position while the camera slows down in front of the tap."""
    left = 1 - min(seconds / ARRIVAL_SECONDS, 1)
    return START_FRAME + (animation.LAST_FRAME - START_FRAME) * (1 - left * left)


def place_water(build, flow, flow_start, seconds, timeline):
    """Moves the drops and the surface of the stream to the given moment."""
    visible = timeline >= animation.STREAM_START + 2
    for drop, (x, y), angle, speed, lift, phase in build.drops:
        flight = 2 * lift / GRAVITY
        t = (seconds + phase * flight) % flight
        drop.location = (x + math.cos(angle) * speed * t, y + math.sin(angle) * speed * t,
                         tower.SLAB_TOP + 0.004 + lift * t - GRAVITY / 2 * t * t)
        drop.hide_render = not visible
    flow.inputs['Location'].default_value[2] = flow_start + STREAM_SPEED * seconds * flow.inputs['Scale'].default_value[2]


def limit_to_water(camera, build):
    """Renders only the part of the picture where water moves."""
    scene = bpy.context.scene
    x, y, _ = build.puddle.location
    corners = [Vector((x + dx, y + dy, tower.SLAB_TOP)) for dx in (-WET_REACH, WET_REACH) for dy in (-WET_REACH, WET_REACH)]
    corners.append(Vector((x, y, WET_HEIGHT)))
    seen = [world_to_camera_view(scene, camera, corner) for corner in corners]
    scene.render.use_border = True
    scene.render.border_min_x = max(0, min(p.x for p in seen))
    scene.render.border_max_x = min(1, max(p.x for p in seen))
    scene.render.border_min_y = max(0, min(p.y for p in seen))
    scene.render.border_max_y = min(1, max(p.y for p in seen))
    scene.render.image_settings.color_mode = 'RGBA'


def main():
    """Builds the scene and renders the sequence, skipping finished pictures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--size', default='1920x1080')
    parser.add_argument('--samples', type=int, default=32)
    parser.add_argument('--shift', type=float, default=0.0)
    options = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    camera, build, _ = build_scene.build(options.shift)
    build_scene.setup_render(*(int(v) for v in options.size.split('x')), options.samples)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = 'PNG'
    for drop in build.drops:
        drop[0].animation_data_clear()
    nodes = bpy.data.materials['Falling water'].node_tree.nodes
    flow = next(node for node in nodes if node.type == 'MAPPING')
    flow_start = flow.inputs['Location'].default_value[2]

    arrival = round(ARRIVAL_SECONDS * PICTURES_PER_SECOND)
    total = arrival + round(STILL_SECONDS * PICTURES_PER_SECOND)
    for picture in range(total):
        path = os.path.join(options.out, f'{picture:03d}.png')
        if os.path.exists(path) and picture != arrival:
            continue
        seconds = picture / PICTURES_PER_SECOND
        timeline = timeline_at(seconds)
        scene.frame_set(int(timeline), subframe=timeline % 1)
        place_water(build, flow, flow_start, seconds, timeline)
        if picture > arrival and not scene.render.use_border:
            limit_to_water(camera, build)
        if os.path.exists(path):
            continue
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
