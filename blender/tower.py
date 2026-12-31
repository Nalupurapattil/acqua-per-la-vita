"""The water tower: base room, slabs, tanks, roof, ladder and pipes.

Dimensions are in metres and follow the project sheet: 2.5 m between column
axes, at least 9 m high, one 3000 L tank per floor, solar panels on the roof.
Local axes: the door face looks along -Y, the outlet face along +X, and the
corner between them points at the camera once the parent is rotated.
"""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import materials

WIDTH = 2.5
HALF = WIDTH / 2
BASE_HEIGHT = 3.1
BAND_TOP = 3.34
MID_SLAB_BOTTOM = 5.72
MID_SLAB_TOP = 5.96
FRAME_TOP = 8.62
COLUMN = 0.25
TANK_RADIUS = 0.84
TANK_HEIGHT = 1.78
SLAB_TOP = 0.16
TOWER_TURN = math.radians(-38)


class TowerBuilder:
    """Builds the tower parts and parents them to one rotated empty."""

    def __init__(self):
        self.root = bpy.data.objects.new('Tower', None)
        bpy.context.scene.collection.objects.link(self.root)
        self.root.rotation_euler[2] = TOWER_TURN
        self.groups = {}
        self.holder = self.root
        self.plaster = materials.painted_plaster()
        self.base_plaster = materials.painted_plaster('Base plaster', see_through=True)
        self.panel = materials.solar_cells()
        self.back_sheet = materials.simple('Panel back sheet', (0.62, 0.64, 0.66, 1), 0.5, 0, 0.06)
        self.aluminium = materials.simple('Aluminium', (0.55, 0.57, 0.60, 1), 0.32, 0.9, 0.08)
        self.brass = materials.simple('Brass', (0.55, 0.36, 0.10, 1), 0.28, 1.0, 0.05)
        self.flow = materials.water('Flowing water', glow=0.30)
        self.clear_water = materials.falling_water()
        self.still = materials.water('Tank water', glow=0.14)
        self.concrete = materials.raw_concrete()
        self.apron_concrete = materials.raw_concrete('Apron concrete', stain=0.6, clip=True)
        self.steel_blue = materials.simple('Blue steel', (0.006, 0.027, 0.078, 1), 0.38, 0.2, rust=0.8)
        self.white = materials.simple('White steel', (0.74, 0.76, 0.77, 1), 0.38, 0.1, 0.18, rust=1.0)
        self.pipe = materials.simple('Black pipe', (0.012, 0.014, 0.018, 1), 0.36)
        self.sheet = materials.simple('Roof sheet', (0.030, 0.060, 0.095, 1), 0.36, 0.55, 0.3, rust=0.7)
        self.sheet_under = materials.simple('Roof underside', (0.38, 0.33, 0.27, 1), 0.6, 0.0, 0.3)
        self.clear_pipe = materials.see_through_pipe()
        self.dark = materials.simple('Gasket', (0.01, 0.01, 0.012, 1), 0.7)
        self.tank = materials.tank_plastic()

    def group(self, name):
        """Starts a named assembly group; parts made next belong to it."""
        if name not in self.groups:
            empty = bpy.data.objects.new(name, None)
            bpy.context.scene.collection.objects.link(empty)
            empty.parent = self.root
            self.groups[name] = empty
        self.holder = self.groups[name]

    def mesh(self, name, build, material, bevel=0.0, smooth=False, parent=True):
        """Creates an object from a bmesh-filling function."""
        data = bpy.data.meshes.new(name)
        bm = bmesh.new()
        build(bm)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(data)
        bm.free()
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        data.materials.append(material)
        if parent:
            obj.parent = self.holder
        if smooth:
            for polygon in data.polygons:
                polygon.use_smooth = True
        if bevel:
            modifier = obj.modifiers.new('Edge', 'BEVEL')
            modifier.width = bevel
            modifier.segments = 3
            modifier.harden_normals = False
        return obj

    def box(self, name, low, high, material, bevel=0.012, parent=True):
        """Creates an axis-aligned box between two corners."""
        def build(bm):
            size = Vector(high) - Vector(low)
            centre = (Vector(high) + Vector(low)) / 2
            bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation(centre) @ Matrix.Diagonal((*size, 1)))
        return self.mesh(name, build, material, bevel, parent=parent)

    def tube(self, name, points, radius, material, parent=True, corner=0.0):
        """Creates a round pipe through the points, with optional swept bends."""
        curve = bpy.data.curves.new(name, 'CURVE')
        curve.dimensions = '3D'
        curve.bevel_depth = radius
        curve.bevel_resolution = 5
        curve.use_fill_caps = True
        path = round_corners([Vector(p) for p in points], corner) if corner else [Vector(p) for p in points]
        spline = curve.splines.new('POLY')
        spline.points.add(len(path) - 1)
        for target, point in zip(spline.points, path):
            target.co = (*point, 1)
        curve.materials.append(material)
        obj = bpy.data.objects.new(name, curve)
        bpy.context.scene.collection.objects.link(obj)
        if parent:
            obj.parent = self.holder
        for item in curve.splines:
            item.use_smooth = True
        return obj

    def collar(self, centre, axis, radius, length, material, parent=True):
        """Creates a pipe fitting: a short, thicker sleeve."""
        axis = Vector(axis).normalized()
        centre = Vector(centre)
        return self.tube('Fitting', [centre - axis * length / 2, centre + axis * length / 2], radius, material, parent)

    # ----- structure -----

    def structure(self):
        """Base room, concrete slabs, columns and top ring beam."""
        self.group('room')
        self.box('Base room', (-HALF, -HALF, SLAB_TOP - 0.05), (HALF, HALF, BASE_HEIGHT), self.base_plaster, 0.02)
        reach = HALF + 0.012
        self.group('lower frame')
        self.box('Lower slab', (-reach, -reach, BASE_HEIGHT), (reach, reach, BAND_TOP), self.concrete, 0.015)
        self.group('upper frame')
        self.box('Middle slab', (-reach, -reach, MID_SLAB_BOTTOM), (reach, reach, MID_SLAB_TOP), self.concrete, 0.015)
        inner = HALF - COLUMN
        for x in (-1, 1):
            for y in (-1, 1):
                low_x, high_x = sorted((x * inner, x * HALF))
                low_y, high_y = sorted((y * inner, y * HALF))
                for name, bottom, top in (('lower frame', BAND_TOP, MID_SLAB_BOTTOM), ('upper frame', MID_SLAB_TOP, FRAME_TOP)):
                    self.group(name)
                    self.box('Column', (low_x, low_y, bottom), (high_x, high_y, top), self.plaster, 0.014)
        beam_bottom = FRAME_TOP - 0.26
        for side in (-1, 1):
            low, high = sorted((side * inner, side * HALF))
            self.box('Beam', (-inner, low, beam_bottom), (inner, high, FRAME_TOP), self.plaster, 0.014)
            self.box('Beam', (low, -inner, beam_bottom), (high, inner, FRAME_TOP), self.plaster, 0.014)

    def footings(self):
        """Four 1.2 m reinforced concrete footings with their column stubs."""
        self.group('footings')
        for x in (-1, 1):
            for y in (-1, 1):
                pad = self.box('Footing pad', (-0.6, -0.6, -1.55), (0.6, 0.6, -1.18), self.concrete, 0.015)
                stub = self.box('Footing stub', (-0.15, -0.15, -1.18), (0.15, 0.15, 0.10), self.concrete, 0.012)
                for part in (pad, stub):
                    part.location = (x * (HALF - 0.12), y * (HALF - 0.12), 0)
                # The plan shows the pads turned 45 degrees to the columns.
                pad.rotation_euler[2] = math.radians(45)

    def door(self):
        """Steel door with frame, hinges and handle, set in the -Y face."""
        self.group('room')
        left, right = -0.55, 0.42
        bottom, top = SLAB_TOP + 0.01, 2.16
        face = -HALF
        rail = 0.045
        self.box('Door leaf', (left, face - 0.018, bottom), (right, face + 0.05, top), self.steel_blue, 0.004)
        for name, low, high in (
                ('Frame', (left - rail, face - 0.032, bottom), (left, face + 0.02, top + rail)),
                ('Frame', (right, face - 0.032, bottom), (right + rail, face + 0.02, top + rail)),
                ('Frame', (left, face - 0.032, top), (right, face + 0.02, top + rail))):
            self.box(name, low, high, self.steel_blue, 0.006)
        for z in (0.55, 1.2, 1.85):
            self.tube('Hinge', [(left + 0.004, face - 0.036, z - 0.06), (left + 0.004, face - 0.036, z + 0.06)], 0.013, self.steel_blue)
        self.box('Lock plate', (right - 0.12, face - 0.026, 1.02), (right - 0.06, face - 0.015, 1.24), self.dark, 0.003)
        self.tube('Handle', [(right - 0.09, face - 0.02, 1.16), (right - 0.09, face - 0.07, 1.16),
                             (right - 0.21, face - 0.07, 1.16)], 0.011, self.white, corner=0.02)

    def roof(self):
        """Mono-pitch corrugated roof on steel rafters."""
        self.group('roof')
        overhang = 0.80
        reach = HALF + overhang
        tilt = math.radians(4.0)
        # The sheet rises towards the front corner, as in the design picture.
        turn = Matrix.Translation((0, 0, FRAME_TOP + 0.13)) @ Matrix.Rotation(tilt, 4, Vector((1, 1, 0)).normalized())
        parts = []
        for index in range(6):
            x = -reach + 0.12 + index * (2 * reach - 0.24) / 5
            parts.append(self.box('Rafter', (x - 0.035, -reach + 0.04, -0.06), (x + 0.035, reach - 0.04, 0.05), self.steel_blue, 0.004))
        for y in (-HALF + 0.12, HALF - 0.12):
            parts.append(self.box('Purlin', (-reach + 0.04, y - 0.05, -0.15), (reach - 0.04, y + 0.05, -0.05), self.steel_blue, 0.004))
        for low, high in (((-reach, -reach, -0.05), (reach, -reach + 0.03, 0.085)), ((-reach, reach - 0.03, -0.05), (reach, reach, 0.085)),
                          ((-reach, -reach, -0.05), (-reach + 0.03, reach, 0.085)), ((reach - 0.03, -reach, -0.05), (reach, reach, 0.085))):
            parts.append(self.box('Fascia', low, high, self.steel_blue, 0.004))
        parts.append(self.box('Ceiling', (-reach + 0.03, -reach + 0.03, 0.052), (reach - 0.03, reach - 0.03, 0.06), self.sheet_under, 0))

        def corrugated(bm):
            ribs = 26
            pitch = (2 * reach + 0.08) / ribs
            profile = []
            for rib in range(ribs):
                start = -reach - 0.04 + rib * pitch
                for offset, height in ((0.0, 0.0), (0.62, 0.0), (0.72, 0.035), (0.90, 0.035)):
                    profile.append((start + offset * pitch, 0.088 + height))
            profile.append((reach + 0.04, 0.088))
            front = [bm.verts.new((x, -reach - 0.05, z)) for x, z in profile]
            back = [bm.verts.new((x, reach + 0.05, z)) for x, z in profile]
            for i in range(len(profile) - 1):
                bm.faces.new((front[i], front[i + 1], back[i + 1], back[i]))
        sheet = self.mesh('Roof sheet', corrugated, self.sheet)
        sheet.modifiers.new('Thickness', 'SOLIDIFY').thickness = 0.006
        parts.append(sheet)
        parts += self.solar_panels(reach)
        for part in parts:
            part.matrix_local = turn

    def solar_panels(self, reach):
        """Two framed fields of three modules each, as drawn on the roof plan."""
        self.group('panels')
        parts = []
        lift = 0.17
        gap = 0.05
        depth = reach - 0.10
        for side in (-1, 1):
            low_x, high_x = sorted((side * gap / 2, side * (reach - 0.08)))
            for module in range(3):
                low_y = -depth + module * 2 * depth / 3 + 0.012
                high_y = -depth + (module + 1) * 2 * depth / 3 - 0.012
                parts.append(self.box('Module frame', (low_x, low_y, lift), (high_x, high_y, lift + 0.040), self.aluminium, 0.003))
                parts.append(self.box('Solar cells', (low_x + 0.02, low_y + 0.02, lift + 0.030), (high_x - 0.02, high_y - 0.02, lift + 0.043), self.panel, 0))
                parts.append(self.box('Back sheet', (low_x + 0.02, low_y + 0.02, lift - 0.004), (high_x - 0.02, high_y - 0.02, lift + 0.002), self.back_sheet, 0))
            for y in (-depth * 0.62, depth * 0.62):
                parts.append(self.box('Mounting rail', (low_x, y - 0.02, 0.11), (high_x, y + 0.02, lift), self.aluminium, 0.003))
        return parts

    # ----- water equipment -----

    def tank_at(self, floor, name):
        """Ribbed polyethylene tank with shoulder, lugs and screw lid."""
        profile = [(0.0, 0.0), (TANK_RADIUS - 0.05, 0.0), (TANK_RADIUS, 0.05)]
        rings = 6
        spacing = (TANK_HEIGHT - 0.30) / rings
        for ring in range(rings):
            start = 0.07 + ring * spacing
            for offset, depth in ((0.00, 0), (0.74, 0), (0.79, 0.012), (0.85, 0.026), (0.91, 0.012), (0.96, 0)):
                profile.append((TANK_RADIUS - depth, start + offset * spacing))
        for angle in range(0, 91, 10):
            profile.append((TANK_RADIUS - 0.14 + 0.14 * math.cos(math.radians(angle)),
                            TANK_HEIGHT - 0.20 + 0.10 * math.sin(math.radians(angle))))
        profile += [(0.30, TANK_HEIGHT - 0.02), (0.27, TANK_HEIGHT), (0.27, TANK_HEIGHT + 0.05), (0.25, TANK_HEIGHT + 0.07), (0.0, TANK_HEIGHT + 0.075)]

        def lathe(bm):
            segments = 96
            rows = []
            for radius, z in profile:
                if radius == 0:
                    rows.append([bm.verts.new((0, 0, z))])
                    continue
                rows.append([bm.verts.new((radius * math.cos(2 * math.pi * s / segments),
                                           radius * math.sin(2 * math.pi * s / segments), z)) for s in range(segments)])
            for lower, upper in zip(rows, rows[1:]):
                for s in range(segments):
                    t = (s + 1) % segments
                    if len(lower) == 1:
                        bm.faces.new((lower[0], upper[t], upper[s]))
                    elif len(upper) == 1:
                        bm.faces.new((lower[s], lower[t], upper[0]))
                    else:
                        bm.faces.new((lower[s], lower[t], upper[t], upper[s]))
        self.group(name.lower())
        tank = self.mesh(name, lathe, self.tank, smooth=True)
        tank.location.z = floor
        for quarter in range(4):
            angle = math.radians(45 + 90 * quarter)
            lug = self.box('Tank lug', (-0.09, -0.12, 0), (0.09, 0.12, 0.17), self.tank, 0.03)
            lug.location = (0.62 * math.cos(angle), 0.62 * math.sin(angle), floor + TANK_HEIGHT - 0.13)
            lug.rotation_euler[2] = angle
        return tank

    def ladder(self):
        """White access ladder with safety cage, fixed near the front corner."""
        self.group('ladder')
        centre, spread = 0.93, 0.19
        stand_off = -HALF - 0.13
        bottom, top = 0.95, 7.05
        for x in (centre - spread, centre + spread):
            self.tube('Ladder rail', [(x, stand_off, bottom), (x, stand_off, top)], 0.021, self.white)
            for z in (1.02, 3.22, 5.84):
                self.tube('Ladder bracket', [(x, stand_off, z), (x, -HALF + 0.01, z)], 0.017, self.white)
                self.box('Bracket plate', (x - 0.05, -HALF - 0.016, z - 0.05), (x + 0.05, -HALF - 0.012 + 0.004, z + 0.05), self.white, 0.003)
        rungs = int((top - bottom) / 0.29)
        for rung in range(1, rungs + 1):
            z = bottom + rung * 0.29
            self.tube('Rung', [(centre - spread, stand_off, z), (centre + spread, stand_off, z)], 0.013, self.white)
        cage_bottom, cage_radius = 2.95, 0.30

        def hoop_point(angle):
            return (centre + cage_radius * math.sin(angle), stand_off - 0.20 - cage_radius * math.cos(angle) + 0.02)
        limit = math.radians(128)
        for z in (cage_bottom, 4.32, 5.69, top):
            arc = [(centre - spread, stand_off, z)]
            arc += [(*hoop_point(-limit + 2 * limit * i / 24), z) for i in range(25)]
            arc.append((centre + spread, stand_off, z))
            self.tube('Cage hoop', arc, 0.017, self.white)
        for degrees in (-88, -44, 0, 44, 88):
            x, y = hoop_point(math.radians(degrees))
            self.tube('Cage strap', [(x, y, cage_bottom), (x, y, top)], 0.012, self.white)

    def pipework(self):
        """Riser on the left of the tanks and the outlet on the +X face."""
        self.group('pipes')
        x, y, r = -1.06, -0.38, 0.036
        upper_inlet = MID_SLAB_TOP + TANK_HEIGHT - 0.24
        # The riser comes up from the buried pipe through the technical room.
        riser = [(x, y, -0.55), (x, y, upper_inlet), (-0.55, y, upper_inlet)]
        self.tube('Riser', riser, r, self.clear_pipe, corner=0.08)
        self.riser_water = self.water_tube('Riser water', riser, r * 1.02, 0.08)
        for z in (BAND_TOP + 0.05, 4.5, MID_SLAB_BOTTOM - 0.05, MID_SLAB_TOP + 0.06, 6.9):
            self.collar((x, y, z), (0, 0, 1), r + 0.012, 0.07, self.pipe)
        link = [(0.30, 0.78, MID_SLAB_TOP + 0.10), (0.30, 1.02, MID_SLAB_TOP + 0.10), (0.30, 1.02, BAND_TOP + TANK_HEIGHT - 0.25), (0.30, 0.70, BAND_TOP + TANK_HEIGHT - 0.25)]
        self.tube('Tank link', link, r, self.pipe, corner=0.07)
        out_x, out_y = HALF + 0.09, -0.45
        outlet = [(0.60, out_y, BAND_TOP + 0.10), (out_x, out_y, BAND_TOP + 0.10), (out_x, out_y, 1.06), (out_x + 0.16, out_y, 1.06), (out_x + 0.16, out_y, 0.94)]
        self.tube('Outlet', outlet, r, self.clear_pipe, corner=0.07)
        self.outlet_water = self.water_tube('Outlet water', outlet, r * 1.02, 0.07)
        self.collar((HALF - 0.16, out_y, BAND_TOP + 0.10), (1, 0, 0), r + 0.016, 0.09, self.pipe)
        for z in (2.9, 2.0, 1.3):
            self.collar((out_x, out_y, z), (0, 0, 1), r + 0.012, 0.06, self.pipe)
            self.box('Pipe clip', (HALF - 0.005, out_y - 0.05, z - 0.02), (HALF + 0.07, out_y + 0.05, z + 0.02), self.white, 0.003)
        self.tap(out_x + 0.16, out_y)

    def tap(self, x, y):
        """Brass outlet with the falling stream."""
        self.collar((x, y, 0.985), (0, 0, 1), 0.045, 0.10, self.brass)
        self.collar((x, y, 0.915), (0, 0, 1), 0.026, 0.09, self.brass)
        self.tube('Tap spindle', [(x, y, 1.03), (x, y, 1.13)], 0.011, self.brass)
        self.tube('Tap lever', [(x, y - 0.055, 1.13), (x, y + 0.055, 1.13)], 0.010, self.brass)
        self.falling_water(x, y)

    def falling_water(self, x, y, seed=5):
        """Open stream hitting the concrete, with a wet patch and flying drops."""
        # Kept out of the pipe group, which appears long before the water runs.
        self.holder = self.root
        rng = random.Random(seed)
        top, steps = 0.88, 26
        points = []
        for step in range(steps + 1):
            fall = step / steps
            wander = 0.006 * fall
            points.append((x + rng.uniform(-wander, wander), y + rng.uniform(-wander, wander), top - (top - SLAB_TOP) * fall))
        self.stream = self.tube('Stream', points, 0.017, self.clear_water)
        for point, step in zip(self.stream.data.splines[0].points, range(steps + 1)):
            # A free stream narrows as it speeds up, then breaks into lumps.
            fall = step / steps
            point.radius = 1.0 - 0.30 * fall + rng.uniform(-0.22, 0.22) * fall

        def patch(bm):
            centre = bm.verts.new((0, 0, 0.002))
            rim = []
            for index in range(72):
                angle = 2 * math.pi * index / 72
                reach = 0.42 + 0.12 * math.sin(angle * 2 + 1) + 0.05 * math.sin(angle * 5) + 0.02 * math.sin(angle * 13)
                rim.append(bm.verts.new((reach * math.cos(angle), reach * math.sin(angle), 0.002)))
            for index in range(72):
                bm.faces.new((centre, rim[index], rim[(index + 1) % 72]))
        self.puddle = self.mesh('Wet patch', patch, materials.wet_film())
        self.puddle.location = (x, y, SLAB_TOP)
        self.drops = []
        for _ in range(70):
            size = rng.uniform(0.0022, 0.0065)

            def ball(bm, size=size):
                bmesh.ops.create_icosphere(bm, subdivisions=2, radius=size)
            drop = self.mesh('Drop', ball, self.clear_water, smooth=True)
            angle, speed, lift = rng.uniform(0, 2 * math.pi), rng.uniform(0.25, 0.9), rng.uniform(0.7, 1.7)
            self.drops.append((drop, (x, y), angle, speed, lift, rng.random()))

    def water_tube(self, name, points, radius, corner=0.0, parent=True):
        """Water inside a pipe; its bevel end is animated to make it advance."""
        return self.tube(name, points, radius, self.flow, parent, corner)

    def tank_water(self, floor, name):
        """Water body that rises when its Z scale is animated."""
        def build(bm):
            bmesh.ops.create_cone(bm, cap_ends=True, segments=96, radius1=TANK_RADIUS - 0.045, radius2=TANK_RADIUS - 0.045,
                                  depth=1, matrix=Matrix.Translation((0, 0, 0.5)))
        self.holder = self.root
        water = self.mesh(name, build, self.still)
        water.location.z = floor + 0.03
        water.scale.z = 0.001
        return water

    def technical_room(self):
        """Pump controller seen when the wall turns transparent."""
        self.group('room')
        self.box('Controller', (-0.90, -0.05, 1.25), (-0.72, 0.35, 1.80), self.white, 0.015)
        self.tube('Cable', [(-0.95, 0.15, 1.25), (-0.95, 0.15, 0.2)], 0.014, self.dark)
        self.group('pipes')
        self.tube('Cable up', [(-0.95, 0.15, 1.80), (-0.95, 0.15, FRAME_TOP)], 0.014, self.dark)

    # ----- ground works -----

    def apron(self):
        """Polygonal concrete apron and the footpath leading to it."""
        outline = [(-4.35, -0.7), (0.35, -3.35), (1.25, -2.75), (4.0, -0.55), (3.6, 1.6), (0.8, 3.3), (-2.9, 2.2)]
        path = [(1.25, -2.75), (0.98, -2.93), (3.35, -7.8), (4.75, -7.15), (2.35, -1.87)]

        def slab(points, top):
            def build(bm):
                upper = [bm.verts.new((x, y, top)) for x, y in points]
                lower = [bm.verts.new((x, y, -0.12)) for x, y in points]
                bm.faces.new(upper)
                bm.faces.new(lower[::-1])
                for i in range(len(points)):
                    j = (i + 1) % len(points)
                    bm.faces.new((upper[i], lower[i], lower[j], upper[j]))
            return build
        self.paving = [self.mesh('Apron', slab(outline, SLAB_TOP), self.apron_concrete, 0.02, parent=False),
                       self.mesh('Footpath', slab(path, SLAB_TOP - 0.035), self.apron_concrete, 0.02, parent=False)]
        joint = materials.simple('Joint', (0.07, 0.035, 0.02, 1), 0.95, clip=True)
        for start, end in (((0.35, -3.3), (0.02, -1.78)), ((-4.0, -0.65), (-1.75, 0.2)), ((3.9, -0.5), (1.75, 0.3))):
            self.paving.append(self.tube('Joint', [(*start, SLAB_TOP - 0.004), (*end, SLAB_TOP - 0.004)], 0.009, joint, parent=False))
        for t in (0.33, 0.66):
            a = Vector((0.98, -2.93)).lerp(Vector((3.35, -7.8)), t)
            b = Vector((2.35, -1.87)).lerp(Vector((4.75, -7.15)), t)
            self.paving.append(self.tube('Joint', [(*a, SLAB_TOP - 0.039), (*b, SLAB_TOP - 0.039)], 0.009, joint, parent=False))

    def build(self):
        """Builds the whole tower."""
        self.footings()
        self.structure()
        self.door()
        self.roof()
        self.tank_at(BAND_TOP, 'Lower tank')
        self.tank_at(MID_SLAB_TOP, 'Upper tank')
        self.upper_water = self.tank_water(MID_SLAB_TOP, 'Upper water')
        self.lower_water = self.tank_water(BAND_TOP, 'Lower water')
        self.technical_room()
        self.ladder()
        self.pipework()
        self.apron()
        return self


def round_corners(points, radius, steps=8):
    """Replaces each inner corner of a polyline with a short curve."""
    result = [points[0]]
    for before, corner, after in zip(points, points[1:], points[2:]):
        reach_in = min(radius, (before - corner).length / 2)
        reach_out = min(radius, (after - corner).length / 2)
        start = corner + (before - corner).normalized() * reach_in
        end = corner + (after - corner).normalized() * reach_out
        for i in range(steps + 1):
            t = i / steps
            result.append(start.lerp(corner, t).lerp(corner.lerp(end, t), t))
    result.append(points[-1])
    return result
