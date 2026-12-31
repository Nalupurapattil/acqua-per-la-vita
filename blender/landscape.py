"""Red-earth savanna around the tower: terrain, grass, shrubs, trees and sky."""
import math
import random

import bmesh
import bpy
from mathutils import Vector, noise

import materials

SEED = 11


def link(name, data, collection=None):
    """Creates an object for the data and links it to a collection."""
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def terrain_height(x, y):
    """Ground height: flat by the tower, rolling away from it."""
    distance = math.hypot(x, y)
    rolling = 1.3 * noise.noise(Vector((x * 0.018, y * 0.018, 3))) * min(1, max(0, (distance - 14) / 60))
    uneven = 0.10 * noise.noise(Vector((x * 0.35, y * 0.35, 9))) * min(1, max(0, (distance - 3) / 6))
    return rolling + uneven


def terrain():
    """Polar grid: fine near the tower, coarse at the horizon."""
    mesh = bpy.data.meshes.new('Terrain')
    bm = bmesh.new()
    rings = [0.0] + [0.35 * 1.052 ** i for i in range(150)]
    segments = 220
    rows = []
    for radius in rings:
        if radius == 0:
            rows.append([bm.verts.new((0, 0, 0))])
            continue
        row = []
        for s in range(segments):
            a = 2 * math.pi * s / segments
            x, y = radius * math.cos(a), radius * math.sin(a)
            row.append(bm.verts.new((x, y, terrain_height(x, y))))
        rows.append(row)
    for lower, upper in zip(rows, rows[1:]):
        for s in range(segments):
            t = (s + 1) % segments
            if len(lower) == 1:
                bm.faces.new((lower[0], upper[s], upper[t]))
            else:
                bm.faces.new((lower[s], upper[s], upper[t], lower[t]))
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.materials.append(materials.ground())
    return link('Terrain', mesh)


def grass_clump(name, rng, blades, height, spread, material):
    """One tuft of curved, tapering blades."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    for _ in range(blades):
        angle = rng.uniform(0, 2 * math.pi)
        base = Vector((rng.gauss(0, spread), rng.gauss(0, spread), 0))
        lean = Vector((math.cos(angle), math.sin(angle), 0)) * rng.uniform(0.15, 0.75)
        side = Vector((-math.sin(angle), math.cos(angle), 0)) * rng.uniform(0.0022, 0.0045)
        length = height * rng.uniform(0.45, 1.15)
        previous = None
        for step in range(5):
            t = step / 4
            centre = base + Vector((0, 0, length * t * (1 - 0.18 * t))) + lean * length * t * t
            width = side * (1 - t * 0.92)
            pair = (bm.verts.new(centre - width), bm.verts.new(centre + width))
            if previous:
                bm.faces.new((previous[0], previous[1], pair[1], pair[0]))
            previous = pair
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    return mesh


def add_leaf(bm, centre, direction, size, rng):
    """Adds one small folded leaf."""
    direction = direction.normalized()
    side = direction.cross(Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.2, 1)))).normalized() * size * 0.32
    tip = centre + direction * size
    middle = centre + direction * size * 0.5
    verts = [bm.verts.new(p) for p in (centre, middle + side, tip, middle - side)]
    bm.faces.new(verts)


def tube_between(bm, a, b, radius_a, radius_b, sides=7):
    """Adds a tapered branch segment."""
    axis = (b - a).normalized()
    across = axis.orthogonal().normalized()
    other = axis.cross(across)
    rows = []
    for point, radius in ((a, radius_a), (b, radius_b)):
        rows.append([bm.verts.new(point + (across * math.cos(2 * math.pi * s / sides) + other * math.sin(2 * math.pi * s / sides)) * radius) for s in range(sides)])
    for s in range(sides):
        t = (s + 1) % sides
        bm.faces.new((rows[0][s], rows[0][t], rows[1][t], rows[1][s]))


def woody_plant(name, rng, kind, bark, leaves):
    """Grows a tree or shrub: 'umbrella', 'round' or 'shrub'."""
    wood, green = bmesh.new(), bmesh.new()
    settings = {
        'umbrella': dict(height=5.4, trunk=0.17, levels=6, leaf=0.085, leaves=30, puff=0.42, spread=0.80),
        'round': dict(height=5.8, trunk=0.16, levels=6, leaf=0.13, leaves=34, puff=0.46, spread=0.62),
        'shrub': dict(height=1.9, trunk=0.035, levels=5, leaf=0.075, leaves=36, puff=0.24, spread=0.70),
    }[kind]

    def clothe(point, amount):
        flat = 0.42 if kind == 'umbrella' else 0.85
        for _ in range(amount):
            offset = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1) * flat)) * settings['puff'] * 0.62
            add_leaf(green, point + offset, Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 0.8))), settings['leaf'] * rng.uniform(0.7, 1.3), rng)

    def grow(start, direction, length, radius, level):
        bend = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 0.6))) * 0.24
        middle = start + direction * length * 0.5
        end = middle + (direction + bend).normalized() * length * 0.5
        tube_between(wood, start, middle, radius, radius * 0.86)
        tube_between(wood, middle, end, radius * 0.86, radius * 0.70)
        if level <= 1:
            clothe(end, settings['leaves'])
        if level == 0:
            return
        children = 3 if rng.random() < 0.55 else 2
        for child in range(children):
            around = 2 * math.pi * (child + rng.random() * 0.6) / children
            outward = Vector((math.cos(around), math.sin(around), 0))
            turned = (direction + outward * settings['spread'] * rng.uniform(0.7, 1.25)).normalized()
            if kind == 'umbrella' and level <= 4:
                # Upper limbs flatten out, which gives the parasol crown.
                turned = Vector((turned.x, turned.y, turned.z * 0.40 + 0.06)).normalized()
            grow(end, turned, length * rng.uniform(0.66, 0.84), radius * 0.62, level - 1)

    if kind == 'shrub':
        for stem in range(6):
            a = 2 * math.pi * stem / 6 + rng.random()
            grow(Vector((0, 0, -0.05)), Vector((math.cos(a) * 0.75, math.sin(a) * 0.75, 0.85)).normalized(), 0.45, settings['trunk'], 3)
    else:
        lean = Vector((rng.uniform(-0.2, 0.2), rng.uniform(-0.2, 0.2), 1)).normalized()
        grow(Vector((0, 0, -0.1)), lean, settings['height'] * 0.36, settings['trunk'], settings['levels'] - 1)
    mesh = bpy.data.meshes.new(name)
    offset = len(wood.faces)
    scratch = bpy.data.meshes.new('scratch')
    green.to_mesh(scratch)
    wood.from_mesh(scratch)
    wood.faces.ensure_lookup_table()
    for face in wood.faces[offset:]:
        face.material_index = 1
    wood.to_mesh(mesh)
    wood.free()
    green.free()
    mesh.materials.append(bark)
    mesh.materials.append(leaves)
    return mesh


def scatter(name, meshes, placements):
    """Instances meshes on points with geometry nodes, which keeps memory low."""
    library = bpy.data.collections.new(name + ' library')
    for index, mesh in enumerate(meshes):
        # Zero-padded names keep the pick order stable.
        link(f'{name} {index:02d}', mesh, library)
    points = bpy.data.meshes.new(name)
    points.from_pydata([p[0] for p in placements], [], [])
    for attribute, kind, column in (('turn', 'FLOAT_VECTOR', 1), ('size', 'FLOAT', 2), ('pick', 'INT', 3)):
        layer = points.attributes.new(attribute, kind, 'POINT')
        for i, placement in enumerate(placements):
            if kind == 'FLOAT_VECTOR':
                layer.data[i].vector = placement[column]
            else:
                layer.data[i].value = placement[column]
    carrier = link(name, points)
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    tree.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    n = materials.Nodes(tree)
    enter, leave = n.add('NodeGroupInput'), n.add('NodeGroupOutput')
    source = n.add('GeometryNodeCollectionInfo', {'Collection': library, 'Separate Children': True, 'Reset Children': True})

    def read(attribute, kind):
        node = n.add('GeometryNodeInputNamedAttribute', data_type=kind)
        node.inputs['Name'].default_value = attribute
        return next(o for o in node.outputs if o.name == 'Attribute' and o.enabled)
    turn = n.add('FunctionNodeEulerToRotation', {0: read('turn', 'FLOAT_VECTOR')}).outputs[0]
    placed = n.add('GeometryNodeInstanceOnPoints', {
        'Points': enter.outputs[0], 'Instance': source.outputs[0], 'Pick Instance': True,
        'Instance Index': read('pick', 'INT'), 'Rotation': turn, 'Scale': read('size', 'FLOAT')})
    tree.links.new(placed.outputs[0], leave.inputs[0])
    carrier.modifiers.new('Scatter', 'NODES').node_group = tree
    return carrier


def on_concrete(x, y):
    """True on the apron or the footpath, where nothing may grow."""
    if -4.7 < x < 4.3 and -3.4 - 0.1 * abs(x) < y < 3.5 and abs(x) * 0.62 + abs(y) < 3.95:
        return True
    along = (-1.9 - y) / 5.2
    return 0 < along < 1.25 and 0.7 + 2.3 * along < x < 2.75 + 2.35 * along


def vegetation():
    """Scatters grass, shrubs and trees."""
    rng = random.Random(SEED)
    dry = materials.foliage('Dry grass', (0.36, 0.29, 0.11, 1), (0.20, 0.22, 0.055, 1), 0.4)
    green = materials.foliage('Green grass', (0.11, 0.17, 0.028, 1), (0.21, 0.26, 0.05, 1), 0.4)
    leaves = materials.foliage('Leaves', (0.045, 0.085, 0.018, 1), (0.10, 0.145, 0.032, 1), 0.3)
    leaves_light = materials.foliage('Light leaves', (0.09, 0.14, 0.025, 1), (0.16, 0.20, 0.05, 1), 0.35)
    bark = materials.bark()
    clumps = [grass_clump(f'Clump {i}', rng, 46, h, s, m) for i, (h, s, m) in enumerate((
        (0.55, 0.10, dry), (0.75, 0.13, dry), (0.42, 0.12, green), (0.60, 0.15, green), (0.90, 0.16, dry), (0.22, 0.09, green)))]
    placements = []
    while len(placements) < 60000:
        radius = 3.2 + 95 * rng.random() ** 1.55
        angle = rng.uniform(0, 2 * math.pi)
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        if on_concrete(x, y):
            continue
        patch = noise.noise(Vector((x * 0.16, y * 0.16, 1))) + 0.5 * noise.noise(Vector((x * 0.5, y * 0.5, 4)))
        edge = (radius - 8.2) / 7.0 + patch * 0.9
        if edge < rng.random() * 0.75 and rng.random() > 0.012:
            continue
        pick = rng.choice((0, 0, 1, 1, 2, 3, 4)) if radius > 11 else rng.choice((0, 2, 2, 3, 5, 5))
        size = rng.uniform(0.65, 1.3) * (1 + max(0, radius - 30) / 45)
        placements.append(((x, y, terrain_height(x, y) - 0.02), (rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1), rng.uniform(0, 6.3)), size, pick))
    scatter('Grass', clumps, placements)

    shrubs = [woody_plant(f'Shrub {i}', rng, 'shrub', bark, m) for i, m in enumerate((leaves, leaves_light, leaves, leaves_light))]
    placements = [((x, y, terrain_height(x, y)), (0, 0, rng.uniform(0, 6)), s, i % 4) for i, (x, y, s) in enumerate((
        (-9.5, 9, 1.15), (-7.6, 13, 1.5), (10.5, 10.5, 1.3), (7.2, 15, 1.35), (13, 16, 1.6), (-13.5, 12, 1.3), (9.0, 6.4, 0.75)))]
    while len(placements) < 420:
        radius, angle = rng.uniform(20, 170), rng.uniform(0.05, math.pi - 0.05)
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        placements.append(((x, y, terrain_height(x, y)), (0, 0, rng.uniform(0, 6)), rng.uniform(0.8, 1.9) * (1 + radius / 260), rng.randrange(4)))
    scatter('Shrubs', shrubs, placements)

    trees = [woody_plant(f'Tree {i}', rng, kind, bark, m) for i, (kind, m) in enumerate((
        ('umbrella', leaves), ('umbrella', leaves_light), ('umbrella', leaves), ('round', leaves_light), ('round', leaves)))]
    placements = [((x, y, terrain_height(x, y)), (0, 0, turn), s, pick) for x, y, s, pick, turn in (
        (-17, 27, 1.05, 0, 0.4), (-11.5, 23, 0.72, 3, 2.0), (-32, 42, 1.0, 1, 1.0), (22, 44, 1.05, 1, 0.2), (14, 58, 1.0, 2, 3.0), (31, 52, 1.0, 4, 1.4))]
    while len(placements) < 190:
        radius, angle = rng.uniform(65, 260), rng.uniform(0.1, math.pi - 0.1)
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        placements.append(((x, y, terrain_height(x, y)), (0, 0, rng.uniform(0, 6)), rng.uniform(0.75, 1.35), rng.randrange(5)))
    scatter('Trees', trees, placements)


def stone_mesh(name, rng, material):
    """One irregular pebble, about 1 m across before scaling."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.5)
    offset = Vector((rng.uniform(0, 50), rng.uniform(0, 50), rng.uniform(0, 50)))
    squash = Vector((rng.uniform(0.8, 1.2), rng.uniform(0.6, 1.0), rng.uniform(0.45, 0.75)))
    for vert in bm.verts:
        vert.co *= 1 + 0.38 * noise.noise(vert.co * 2.1 + offset) + 0.10 * noise.noise(vert.co * 6 + offset)
        vert.co = Vector((vert.co.x * squash.x, vert.co.y * squash.y, vert.co.z * squash.z))
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.materials.append(material)
    return mesh


def loose_stones():
    """Gravel and pebbles on the bare earth, densest near the tower."""
    rng = random.Random(SEED + 1)
    material = materials.stone()
    meshes = [stone_mesh(f'Pebble {i}', rng, material) for i in range(8)]
    placements = []
    while len(placements) < 26000:
        radius = 2.4 + 17 * rng.random() ** 1.25
        angle = rng.uniform(0, 2 * math.pi)
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        if on_concrete(x, y) or noise.noise(Vector((x * 0.7, y * 0.7, 7))) < rng.uniform(-0.6, 0.3):
            continue
        # Mostly grit, now and then a fist-sized stone.
        size = min(0.16, 0.012 * rng.paretovariate(1.7))
        placements.append(((x, y, terrain_height(x, y) + size * 0.12), (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(0, 6.3)), size, rng.randrange(8)))
    scatter('Pebbles', meshes, placements)


def hills():
    """Low hazy ridge at the horizon."""
    mesh = bpy.data.meshes.new('Hills')
    bm = bmesh.new()
    top, bottom = [], []
    for i in range(241):
        a = math.pi * i / 240
        x, y = 720 * math.cos(a), 720 * math.sin(a)
        h = 9 + 15 * noise.fractal(Vector((i * 0.045, 0, 2)), 1.0, 2.0, 5)
        top.append(bm.verts.new((x, y, max(2, h))))
        bottom.append(bm.verts.new((x * 0.93, y * 0.93, -8)))
    for i in range(240):
        bm.faces.new((bottom[i], bottom[i + 1], top[i + 1], top[i]))
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(materials.foliage('Far hills', (0.10, 0.13, 0.05, 1), (0.13, 0.15, 0.06, 1), 0.0))
    return link('Hills', mesh)


def sky(sun_elevation=34, sun_rotation=205):
    """Physical sky with thin procedural clouds, plus a matching sun lamp."""
    world = bpy.data.worlds.new('Sky')
    bpy.context.scene.world = world
    world.use_nodes = True
    world.node_tree.nodes.clear()
    n = materials.Nodes(world.node_tree)
    out = n.add('ShaderNodeOutputWorld')
    air = n.add('ShaderNodeTexSky', sky_type='MULTIPLE_SCATTERING', sun_disc=False,
                sun_elevation=math.radians(sun_elevation), sun_rotation=math.radians(sun_rotation),
                altitude=600, air_density=1.0, aerosol_density=1.1, ozone_density=1.6)
    view = n.add('ShaderNodeTexCoord').outputs['Generated']
    axes = n.add('ShaderNodeSeparateXYZ', {0: view})
    # Project the view direction on a flat cloud layer so clouds shrink towards the horizon.
    height = n.math('MAXIMUM', axes.outputs[2], 0.02)
    plane = n.add('ShaderNodeCombineXYZ', {0: n.math('DIVIDE', axes.outputs[0], n.math('ADD', height, 0.12)),
                                           1: n.math('DIVIDE', axes.outputs[1], n.math('ADD', height, 0.12))})
    stretched = n.add('ShaderNodeMapping', {'Vector': plane.outputs[0], 'Scale': (0.45, 1.5, 1), 'Rotation': (0, 0, 0.35), 'Location': (2.3, 0.7, 0)}).outputs[0]
    wisps = n.add('ShaderNodeTexNoise', {'Vector': stretched, 'Scale': 1.15, 'Detail': 11, 'Roughness': 0.60, 'Distortion': 0.55}).outputs[0]
    cover = n.remap(wisps, 0.47, 0.72, 0, 0.85)
    cover = n.math('MULTIPLY', cover, n.remap(axes.outputs[2], 0.0, 0.16))
    colour = n.mix(cover, air.outputs[0], (1.0, 0.985, 0.97, 1))
    background = n.add('ShaderNodeBackground', {'Color': colour, 'Strength': 0.15})
    # The multiplied sky is far brighter than cloud white, so clouds are scaled to match.
    white = n.add('ShaderNodeBackground', {'Color': (1, 0.98, 0.96, 1), 'Strength': 1.05})
    n.tree.links.new(air.outputs[0], background.inputs['Color'])
    mixed = n.add('ShaderNodeMixShader', {0: cover, 1: background.outputs[0], 2: white.outputs[0]})
    n.tree.links.new(mixed.outputs[0], out.inputs[0])

    lamp = bpy.data.lights.new('Sun', 'SUN')
    lamp.energy = 6.4
    lamp.angle = math.radians(0.6)
    lamp.color = (1.0, 0.90, 0.76)
    sun = link('Sun', lamp)
    # From the front right and above, so the outlet face is lit and the door face is softer.
    direction = Vector((0.76, -0.50, 0.56)).normalized()
    sun.rotation_euler = direction.to_track_quat('Z', 'Y').to_euler()
    return sun


def build():
    """Builds the whole setting."""
    terrain()
    vegetation()
    loose_stones()
    hills()
    sky()
