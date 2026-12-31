"""Camera path, assembly and water timing of the whole sequence.

The timeline has 184 frames in two acts; picture_times() lists what is rendered. Act one builds the well from the parts named in the
project sheet; act two runs water through it. video/plan_film.py decides how
fast the pictures play and passes the label positions on to the website.
"""
import json
import math

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

import borehole
import tower

LAST_FRAME = 183
# Where the camera travels far, more pictures are rendered per timeline frame
# so that movement stays smooth: (from, to, pictures per frame).
FINE_RANGES = ((0, 2, 2), (2, 11, 6), (11, 27, 2), (27, 35, 5), (35, 64, 2), (66, 86, 2),
               (94, 105, 3), (109, 122, 3), (122, 130, 5), (130, 136, 2), (136, 144, 3),
               (144, 151, 5), (151, 157, 2), (170, 181, 2))
DRILLING = (2, 11)
DRILL_LIFTED = 14
CASING_DROP = (13, 20)
PUMP_DROP = (19, 26)

# Act one: ground, drilling, parts, assembly.
CUT_CLOSES = (35, 41)
PARTS_START, PARTS_END = 38, 64
ASSEMBLY_START, ASSEMBLY_END = 68, 86
# Act two: sun, ground opens again, pump, tanks, tap.
CUT_OPENS = (108, 122)
MAIN_FLOW = (133, 148)
RISER_FLOW = (148, 157)
TANKS_FILL = (155, 172)
OUTLET_FLOW = (168, 175)
STREAM_START = 175

# frame: (camera position, target, lens in mm)
CAMERA = {
    # Frames 2 to 11 follow the drill bit, see follow_drill().
    0: ((-2.1, -7.6, 1.1), (-2.6, 0, 0.1), 41),
    15: ((-2.6, -6.3, -11.1), (-2.80, -1.9, -11.7), 41),
    20: ((-2.6, -6.0, -11.0), (-2.80, -1.9, -11.7), 41),
    26: ((-2.7, -5.4, -12.1), (-2.88, -1.9, -12.7), 41),
    28: ((-2.7, -5.5, -11.9), (-2.88, -1.9, -12.5), 41),
    # Straight up along the pipe and out of the ground.
    35: ((-1.9, -8.2, 1.6), (-2.1, 0, 0.9), 41),
    40: ((-0.8, -11.0, 2.6), (0.0, 0, 2.2), 41),
    48: ((0.1, -13.6, 4.3), (0.1, 0, 4.3), 41),
    56: ((0.9, -12.6, 8.6), (0.1, 0, 8.8), 41),
    66: ((0.8, -18.8, 6.4), (0.1, 0, 6.9), 41),
    69: ((0.7, -18.6, 6.2), (0.1, 0, 6.8), 41),
    86: ((-0.3, -13.0, 1.9), (0.0, 0, 4.7), 41),
    91: ((0.1, -12.8, 2.1), (0.0, 0, 4.7), 41),
    105: ((4.2, -6.4, 11.6), (0.1, 0, 7.75), 41),
    109: ((3.9, -7.2, 11.3), (0.0, 0, 7.5), 41),
    122: ((-1.6, -9.8, -0.6), (-2.0, -1.9, -2.6), 41),
    130: ((-2.7, -5.4, -12.1), (-2.88, -1.9, -12.7), 41),
    136: ((-2.7, -5.4, -11.7), (-2.88, -1.9, -12.2), 41),
    142: ((-2.4, -6.2, -6.0), (-2.75, -1.9, -6.6), 41),
    151: ((0.6, -10.4, 4.4), (-0.25, 0, 4.4), 41),
    168: ((3.3, -8.4, 6.5), (0.0, 0, 6.1), 41),
    178: ((2.7, -4.7, 1.5), (0.86, -1.2, 0.95), 41),
    183: ((2.35, -3.75, 1.15), (0.92, -1.25, 0.66), 41),
}
# Focus follows the target; everything far behind it softens like in a photo.
APERTURE = 3.2

# group: (screen shift right, lift) while the parts float apart, in metres.
EXPLODED = {
    'footings': (0.0, 1.75),
    'room': (0.0, 2.25),
    'lower frame': (0.0, 2.85),
    'upper frame': (0.0, 3.45),
    'roof': (0.0, 4.10),
    'panels': (0.0, 5.00),
    'lower tank': (3.3, 2.5),
    'upper tank': (3.3, 3.2),
    'ladder': (-3.2, 0.5),
}
ARRIVAL_ORDER = ('footings', 'room', 'lower frame', 'lower tank', 'upper frame', 'upper tank', 'roof', 'panels', 'ladder')
ASSEMBLY_ORDER = ('footings', 'room', 'lower frame', 'lower tank', 'upper frame', 'upper tank', 'roof', 'panels', 'ladder')


def key(owner, path, values, index=-1):
    """Keyframes a property from a {frame: value} table."""
    for frame, value in values.items():
        if index >= 0:
            getattr(owner, path)[index] = value
        else:
            setattr(owner, path, value)
        owner.keyframe_insert(path, index=index, frame=frame)


def spline(points, frame):
    """Monotone cubic through the camera table, so moves never overshoot."""
    frames = sorted(points)
    if frame <= frames[0]:
        return points[frames[0]]
    if frame >= frames[-1]:
        return points[frames[-1]]
    i = max(k for k in range(len(frames)) if frames[k] <= frame)
    slope = [(points[b] - points[a]) / (b - a) for a, b in zip(frames, frames[1:])]

    def tangent(k):
        if k in (0, len(frames) - 1) or slope[k - 1] * slope[k] <= 0:
            return 0.0
        return 2 * slope[k - 1] * slope[k] / (slope[k - 1] + slope[k])
    h = frames[i + 1] - frames[i]
    t = (frame - frames[i]) / h
    a, b = points[frames[i]], points[frames[i + 1]]
    return ((2 * t ** 3 - 3 * t ** 2 + 1) * a + (t ** 3 - 2 * t ** 2 + t) * h * tangent(i)
            + (3 * t ** 2 - 2 * t ** 3) * b + (t ** 3 - t ** 2) * h * tangent(i + 1))


def follow_drill():
    """Camera entries that keep the bit in the same place in the picture."""
    start, end = DRILLING
    entries = {}
    for frame in range(start, end + 1):
        # Same ease in and out as the keyframes of the drill.
        t = (frame - start) / (end - start)
        tip = borehole.CASING_BOTTOM * (3 * t * t - 2 * t ** 3)
        entries[frame] = ((-2.55, -5.9, tip + 1.05), (-2.82, -1.9, tip + 0.45), 41)
    return entries


def animate_camera(camera, subject_shift):
    """Bakes the path; subject_shift moves the tower sideways for the text."""
    camera.data.shift_y = 0
    camera.data.shift_x = subject_shift
    camera.rotation_mode = 'QUATERNION'
    camera.data.dof.use_dof = True
    camera.data.dof.aperture_fstop = APERTURE
    path = {**CAMERA, **follow_drill()}
    tables = [{f: value[group][axis] for f, value in path.items()} for group in (0, 1) for axis in range(3)]
    previous = None
    for frame in range(LAST_FRAME + 1):
        values = [spline(table, frame) for table in tables]
        position, target = Vector(values[:3]), Vector(values[3:])
        camera.location = position
        turn = (target - position).to_track_quat('-Z', 'Y')
        if previous and previous.dot(turn) < 0:
            turn.negate()
        camera.rotation_quaternion = previous = turn
        camera.data.dof.focus_distance = (target - position).length - 0.6
        camera.data.dof.keyframe_insert('focus_distance', frame=frame)
        camera.keyframe_insert('location', frame=frame)
        camera.keyframe_insert('rotation_quaternion', frame=frame)


def assemble_tower(build):
    """Parts drop in one by one, float apart, then settle into the tower."""
    # Moves along the screen are turned into the rotated tower's own axes.
    c, s = math.cos(-tower.TOWER_TURN), math.sin(-tower.TOWER_TURN)
    gap = (PARTS_END - PARTS_START - 7) / (len(ARRIVAL_ORDER) - 1)
    for order, name in enumerate(ARRIVAL_ORDER):
        group = build.groups[name]
        right, lift = EXPLODED[name]
        arrive = round(PARTS_START + order * gap)
        settle = ASSEMBLY_START + ASSEMBLY_ORDER.index(name) * 1.25
        far = 15.0 if right == 0 else 0.0
        side = right * 4.2
        key(group, 'location', {arrive: side * c, arrive + 7: right * c, settle: right * c, settle + 8: 0}, 0)
        key(group, 'location', {arrive: side * s, arrive + 7: right * s, settle: right * s, settle + 8: 0}, 1)
        key(group, 'location', {arrive: lift + far, arrive + 7: lift, settle: lift, settle + 8: 0}, 2)
        for part in group.children_recursive:
            show(part, ((0, False), (arrive, True)))
    for part in build.paving:
        key(part, 'location', {0: -0.5, 72: -0.5, 80: 0}, 2)
        show(part, ((0, False), (72, True)))
    for part in build.groups['pipes'].children_recursive:
        show(part, ((0, False), (84, True)))


def show(part, steps):
    """Keys visibility from (frame, visible) pairs."""
    for frame, visible in steps:
        part.hide_render = not visible
        part.keyframe_insert('hide_render', frame=frame)


def picture_times():
    """Timeline position of every rendered picture, in order."""
    times = []
    for frame in range(LAST_FRAME + 1):
        steps = next((n for start, end, n in FINE_RANGES if start <= frame < end), 1)
        times += [frame + step / steps for step in range(steps)] if frame < LAST_FRAME else [frame]
    return times


def picture_name(number):
    """File name of a picture: 142, or 142.25 for one rendered in between."""
    return f'{number:03d}' if isinstance(number, int) else f'{number:06.2f}'


def slide_in(part, window, closed, opened):
    """Lowers a pipe the last metres into the hole."""
    start, end = window
    key(part, 'location', {start: 9.0, end: 0}, 2)
    show(part, ((0, False), (start, True), (closed, False), (opened, True)))


def run_drill(well):
    """Turns the bit down to the aquifer, then pulls it out."""
    start, end = DRILLING
    key(well.drill, 'location', {0: 0, start: 0, end: borehole.CASING_BOTTOM, end + 0.5: borehole.CASING_BOTTOM, DRILL_LIFTED: 3.0}, 2)
    key(well.drill, 'rotation_euler', {frame: frame * 0.9 for frame in range(DRILL_LIFTED + 1)}, 2)
    for part in well.drill_parts:
        show(part, ((0, True), (DRILL_LIFTED, False)))


def install_well(well):
    """Bore, casing, gravel and pump go in one after the other."""
    closed, opened = CUT_CLOSES[0], CUT_OPENS[1] - 3
    window = ((0, True), (closed, False), (opened, True))
    for part in well.section_parts:
        show(part, window)
    for part in well.tower_section:
        show(part, ((0, False), (opened, True)))
    for part in well.earthworks:
        start, end = DRILLING if part.name.startswith('Bore') else (17, 22)
        show(part, ((0, False), (start, True), (closed, False), (opened, True)))
        key(part, 'scale', {0: 0.001, start: 0.001, end: 1}, 2)
    for part in well.casing_parts:
        slide_in(part, CASING_DROP, closed, opened)
    for part in well.pump_parts:
        slide_in(part, PUMP_DROP, closed, opened)
    run_drill(well)
    show(well.standing_water, ((0, False), (19, True), (closed, False), (opened, True)))
    for part in well.head_parts:
        key(part, 'location', {0: 6.0, 20: 6.0, 26: 0}, 2)
        show(part, ((0, False), (20, True)))


def splash(build):
    """Wets the concrete and throws drops around the foot of the stream."""
    begin = STREAM_START + 2
    show(build.puddle, ((0, False), (begin, True)))
    for axis in (0, 1):
        key(build.puddle, 'scale', {0: 0.05, begin: 0.05, LAST_FRAME: 1.0}, axis)
    seconds_per_frame = 0.035
    for drop, (x, y), angle, speed, lift, phase in build.drops:
        show(drop, ((0, False), (begin, True)))
        flight = 2 * lift / 9.81
        for frame in range(begin, LAST_FRAME + 1):
            t = ((frame - begin) * seconds_per_frame + phase * flight) % flight
            drop.location = (x + math.cos(angle) * speed * t, y + math.sin(angle) * speed * t,
                             tower.SLAB_TOP + 0.004 + lift * t - 4.905 * t * t)
            drop.keyframe_insert('location', frame=frame)


def animate(camera, build, well, subject_shift=0.0):
    """Sets every keyframe of the sequence."""
    animate_camera(camera, subject_shift)
    cut = bpy.data.node_groups['SectionClip'].nodes['CutY'].outputs[0]
    cut_moves = {0: borehole.CUT_Y, CUT_CLOSES[0]: borehole.CUT_Y, CUT_CLOSES[1]: borehole.CUT_START_Y - 9,
                 CUT_OPENS[0]: borehole.CUT_START_Y - 9, CUT_OPENS[0] + 1: borehole.CUT_START_Y, CUT_OPENS[1]: borehole.CUT_Y}
    key(cut, 'default_value', cut_moves)
    key(well.wall, 'location', cut_moves, 1)
    install_well(well)
    assemble_tower(build)

    def xray(material, values):
        key(bpy.data.materials[material].node_tree.nodes['XRay'].outputs[0], 'default_value', values)
    xray('Clear pipe', {0: 0, 122: 0, 130: 1})
    xray('Tank plastic', {0: 0, 146: 0, 154: 1, 170: 1, 177: 0.6})
    xray('Base plaster', {0: 0, 140: 0, 147: 1, 155: 1, 164: 0})

    for tube, (start, end) in ((well.main_water, MAIN_FLOW), (build.riser_water, RISER_FLOW),
                               (build.outlet_water, OUTLET_FLOW), (build.stream, (STREAM_START, STREAM_START + 2))):
        tube.data.bevel_factor_mapping_end = 'SPLINE'
        key(tube.data, 'bevel_factor_end', {0: 0, start: 0, end: 1})
        tube.animation_data_clear()
        tube.location.z = 0
        show(tube, ((0, False), (start, True)))
    middle = (TANKS_FILL[0] + TANKS_FILL[1]) // 2
    key(build.upper_water, 'scale', {0: 0.001, TANKS_FILL[0]: 0.001, middle + 4: 1.36, LAST_FRAME: 1.42}, 2)
    key(build.lower_water, 'scale', {0: 0.001, middle - 3: 0.001, TANKS_FILL[1]: 1.22, LAST_FRAME: 1.30}, 2)
    show(build.upper_water, ((0, False), (TANKS_FILL[0], True)))
    show(build.lower_water, ((0, False), (middle - 3, True)))
    splash(build)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, LAST_FRAME


# Stretch of pipe without slots, lowest and highest point in metres.
PLAIN_PIPE_DEPTHS = (-10.0, -1.6)

# label: (group that carries it, point in the group's own axes or in the world)
LABEL_POINTS = {
    'aquifer': (None, (borehole.WELL_X + 1.0, borehole.CUT_Y, -12.2)),
    'casing': ('casing', (borehole.WELL_X + 0.2, borehole.CUT_Y, PLAIN_PIPE_DEPTHS[0])),
    'slots': ('casing', (borehole.WELL_X + 0.2, borehole.CUT_Y, -13.3)),
    'pump': ('pump', (borehole.WELL_X - 0.1, borehole.CUT_Y, -12.6)),
    'footings': ('footings', (tower.HALF + 0.3, -tower.HALF + 0.3, -1.3)),
    'room': ('room', (tower.HALF, 0.4, 1.7)),
    'columns': ('lower frame', (tower.HALF, -tower.HALF + 0.1, 4.6)),
    'slab': ('upper frame', (tower.HALF, 0.9, tower.MID_SLAB_BOTTOM + 0.12)),
    'tanks': ('lower tank', (0.55, 0.60, 4.3)),
    'tanks2': ('upper tank', (0.55, 0.60, 6.9)),
    'panels': ('panels', (2.0, 0.9, tower.FRAME_TOP + 0.3)),
}


def export_labels(camera, build, well, path):
    """Writes each label's position in the picture for every frame."""
    scene = bpy.context.scene
    tracks = {name: [] for name in LABEL_POINTS}
    for time in picture_times():
        scene.frame_set(int(time), subframe=time % 1)
        for name in tracks:
            carrier, point = LABEL_POINTS[name]
            point = Vector(point)
            if name == 'casing':
                # The name rides along the pipe with the camera, so it can be read during the climb.
                lowest, highest = PLAIN_PIPE_DEPTHS
                point.z = min(highest, max(lowest, camera.matrix_world.translation.z))
            if carrier == 'casing':
                point.z += well.casing_parts[0].location.z
            elif carrier == 'pump':
                point.z += well.pump_parts[0].location.z
            elif carrier:
                point = build.groups[carrier].matrix_world @ point
            seen = world_to_camera_view(scene, camera, point)
            tracks[name].append([round(seen.x, 4), round(1 - seen.y, 4)])
    with open(path, 'w', encoding='utf-8') as file:
        json.dump(tracks, file, separators=(',', ':'))
