"""Everything below ground: the cut earth, footing, casing, pump and water.

The project sheet gives no drilling depth, because the geophysical survey will
set it. The depths here are only chosen to make the drawing readable.
"""
import math

import bmesh
import bpy
from mathutils import Vector

import landscape
import materials
import tower

CUT_Y = -1.95
CUT_START_Y = -11.0
WELL_X = -2.95
WATER_TABLE = -9.6
PUMP_TOP = -12.2
CASING_BOTTOM = -14.6
CASING_RADIUS = 0.21
SLOTS_TOP = -10.6


def earth_wall():
    """Vertical earth face that follows the moving cut."""
    mesh = bpy.data.meshes.new('Earth wall')
    bm = bmesh.new()
    xs = [x * 0.25 for x in range(-64, 65)]
    xs = [-260, -120, -60, -30] + xs + [30, 60, 120, 260]
    zs = [None] + [-0.3 - 0.35 * i for i in range(70)] + [-45, -90]
    rows = []
    for z in zs:
        rows.append([bm.verts.new((x, 0, (landscape.terrain_height(x, CUT_Y) if abs(x) < 40 else 0) if z is None else z)) for x in xs])
    for upper, lower in zip(rows, rows[1:]):
        for i in range(len(xs) - 1):
            bm.faces.new((upper[i], lower[i], lower[i + 1], upper[i + 1]))
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(materials.strata(WATER_TABLE))
    wall = landscape.link('Earth wall', mesh)
    wall.location.y = CUT_START_Y
    return wall


class Borehole:
    """Builds the well and keeps references to its animated parts."""

    def __init__(self, builder):
        self.make = builder
        self.wall = earth_wall()
        self.steel = materials.simple('Stainless steel', (0.52, 0.54, 0.56, 1), 0.24, 1.0, 0.04)
        self.pvc = materials.simple('PVC casing', (0.17, 0.25, 0.33, 1), 0.45, 0.0, 0.10)
        self.shadow = materials.simple('Bore shadow', (0.018, 0.016, 0.016, 1), 0.9)
        self.section_parts = []
        self.tower_section = []
        self.earthworks = []
        self.casing_parts = []
        self.pump_parts = []
        self.head_parts = []
        self.drill = None

    def below(self, obj):
        """Marks a part that must stay hidden until the earth is cut."""
        self.section_parts.append(obj)
        return obj

    def collect(self, bucket, obj):
        """Marks an underground part and remembers which step installs it."""
        bucket.append(obj)
        return self.below(obj)

    def half_tube(self, name, radius, bottom, top, material, slotted=False):
        """Rear half of a pipe, open towards the camera; slots let water in."""
        def build(bm):
            steps = 28
            heights = [bottom + (top - bottom) * i / max(1, round((top - bottom) / 0.06)) for i in range(max(1, round((top - bottom) / 0.06)) + 1)]
            rows = [[bm.verts.new((WELL_X + radius * math.cos(math.pi * s / steps), CUT_Y + radius * math.sin(math.pi * s / steps), z))
                     for s in range(steps + 1)] for z in heights]
            for level, (lower, upper) in enumerate(zip(rows, rows[1:])):
                for s in range(steps):
                    if slotted and level % 3 == 1 and s % 7 not in (0, 6):
                        continue
                    bm.faces.new((lower[s], lower[s + 1], upper[s + 1], upper[s]))
        obj = self.make.mesh(name, build, material, smooth=True, parent=False)
        obj.modifiers.new('Thickness', 'SOLIDIFY').thickness = 0.018
        return obj

    def casing(self):
        """PVC casing: closed above, slotted in the aquifer, gravel around it."""
        front = CUT_Y - 0.012
        self.collect(self.earthworks, self.make.box('Gravel left', (WELL_X - 0.40, front, CASING_BOTTOM - 0.15), (WELL_X - CASING_RADIUS, CUT_Y + 0.05, -1.4), materials.gravel(), 0, parent=False))
        self.collect(self.earthworks, self.make.box('Gravel right', (WELL_X + CASING_RADIUS, front, CASING_BOTTOM - 0.15), (WELL_X + 0.40, CUT_Y + 0.05, -1.4), bpy.data.materials['Gravel'], 0, parent=False))
        for x in (-1, 1):
            low, high = sorted((WELL_X + x * CASING_RADIUS, WELL_X + x * 0.40))
            self.collect(self.earthworks, self.make.box('Cement seal', (low, front, -1.4), (high, CUT_Y + 0.05, 0.0), self.make.concrete, 0, parent=False))
        self.collect(self.earthworks, self.make.box('Bore back', (WELL_X - CASING_RADIUS, CUT_Y - 0.004, CASING_BOTTOM), (WELL_X + CASING_RADIUS, CUT_Y + 0.001, -0.02), self.shadow, 0, parent=False))
        self.bore_front = CUT_Y - CASING_RADIUS - 0.02
        for part in (self.half_tube('Casing', CASING_RADIUS, SLOTS_TOP, -0.02, self.pvc),
                     self.half_tube('Slotted casing', CASING_RADIUS, CASING_BOTTOM, SLOTS_TOP, self.pvc, slotted=True)):
            part.location.y = -CASING_RADIUS - 0.01
            self.collect(self.casing_parts, part)
        # Above ground: a closed wellhead, visible from the first frame.
        for bottom, top, radius, material in ((-0.05, 0.42, CASING_RADIUS + 0.01, self.pvc), (0.42, 0.47, CASING_RADIUS + 0.05, self.steel), (0.47, 0.50, CASING_RADIUS + 0.02, self.steel)):
            self.head_parts.append(self.make.tube('Wellhead', [(WELL_X, CUT_Y + 0.26, bottom), (WELL_X, CUT_Y + 0.26, top)], radius, material, parent=False))
        self.head_parts.append(self.make.box('Wellhead plinth', (WELL_X - 0.45, CUT_Y + 0.02, -0.15), (WELL_X + 0.45, CUT_Y + 0.75, 0.10), self.make.apron_concrete, 0.02, parent=False))

    def drill_bit(self):
        """Rotary bit on its drill pipe; the origin of the holder is the tip."""
        self.drill = bpy.data.objects.new('Drill', None)
        bpy.context.scene.collection.objects.link(self.drill)
        self.drill.location = (WELL_X, CUT_Y - 0.21, 0)
        worn = materials.simple('Drill steel', (0.30, 0.29, 0.28, 1), 0.38, 1.0, 0.16, rust=0.8)
        teeth = materials.simple('Drill teeth', (0.34, 0.32, 0.29, 1), 0.42, 1.0, 0.12)
        parts = [self.make.tube('Drill pipe', [(0, 0, 0.75), (0, 0, 18.0)], 0.060, worn, parent=False),
                 self.make.tube('Drill body', [(0, 0, 0.24), (0, 0, 1.68)], 0.100, worn, parent=False)]
        for joint in range(8):
            z = 1.9 + joint * 2.0
            parts.append(self.make.tube('Drill joint', [(0, 0, z), (0, 0, z + 0.26)], 0.082, worn, parent=False))
        # Three toothed cones crush the rock, as on a real rotary bit.
        for cone in range(3):
            around = 2 * math.pi * cone / 3
            outward = Vector((math.cos(around), math.sin(around), 0))
            side = Vector((-outward.y, outward.x, 0))
            hub = outward * 0.095 + Vector((0, 0, 0.12))
            axis = (outward * 0.8 + Vector((0, 0, 0.45))).normalized()
            up = axis.cross(side)
            for along, radius in ((-0.075, 0.045), (-0.030, 0.072), (0.020, 0.088), (0.060, 0.080)):
                parts.append(self.make.collar(hub + axis * along, axis, radius, 0.046, worn, parent=False))
                for tooth in range(11):
                    turn = 2 * math.pi * (tooth + along * 9) / 11
                    spoke = side * math.cos(turn) + up * math.sin(turn)
                    foot = hub + axis * along + spoke * (radius - 0.004)
                    parts.append(self.make.tube('Drill tooth', [foot, foot + spoke * 0.022], 0.010, teeth, parent=False))
            parts.append(self.make.tube('Drill arm', [outward * 0.085 + Vector((0, 0, 0.45)), outward * 0.150 + Vector((0, 0, 0.17))], 0.042, worn, parent=False))
        # Spiral ribs keep the hole straight and make the turning visible.
        for rib in range(4):
            path = []
            for step in range(17):
                angle = 2 * math.pi * rib / 4 + step * 0.13
                path.append((0.118 * math.cos(angle), 0.118 * math.sin(angle), 0.86 + step * 0.045))
            parts.append(self.make.tube('Drill rib', path, 0.030, worn, parent=False))
        for part in parts:
            part.parent = self.drill
        self.drill_parts = parts

    def pump(self):
        """Submersible pump, rising main and power cable."""
        y = CUT_Y - 0.13
        x = WELL_X
        for bottom, top, radius, material in ((PUMP_TOP - 0.62, PUMP_TOP, 0.115, self.steel), (PUMP_TOP - 0.74, PUMP_TOP - 0.62, 0.095, self.shadow),
                                              (PUMP_TOP - 1.45, PUMP_TOP - 0.74, 0.115, self.steel), (PUMP_TOP, PUMP_TOP + 0.10, 0.07, self.steel)):
            self.collect(self.pump_parts, self.make.tube('Pump', [(x, y, bottom), (x, y, top)], radius, material, parent=False))
        for z in (PUMP_TOP - 0.05, PUMP_TOP - 0.58, PUMP_TOP - 0.80, PUMP_TOP - 1.40):
            self.collect(self.pump_parts, self.make.collar((x, y, z), (0, 0, 1), 0.121, 0.025, self.make.aluminium, parent=False))
        # World position of the riser foot inside the technical room.
        c, s = math.cos(tower.TOWER_TURN), math.sin(tower.TOWER_TURN)
        foot = (-1.06 * c + 0.38 * s, -1.06 * s - 0.38 * c)
        route = [(x, y, PUMP_TOP + 0.05), (x, y, -0.55), (foot[0], y, -0.55), (foot[0], foot[1], -0.55)]
        self.collect(self.pump_parts, self.make.tube('Rising main', route, 0.050, self.make.clear_pipe, parent=False, corner=0.14))
        self.main_water = self.collect(self.pump_parts, self.make.water_tube('Main water', route, 0.052, 0.14, parent=False))
        self.collect(self.pump_parts, self.make.tube('Pump cable', [(x + 0.14, y, PUMP_TOP - 0.3), (x + 0.10, y, PUMP_TOP + 0.3), (x + 0.10, y, -0.62), (foot[0], y, -0.62)], 0.012, self.shadow, parent=False, corner=0.1))

    def well_water(self):
        """Ground water standing in the casing, transparent towards the camera."""
        def build(bm):
            steps = 24
            r = CASING_RADIUS - 0.02
            rows = [[bm.verts.new((WELL_X + r * math.cos(math.pi * s / steps), CUT_Y - CASING_RADIUS + 0.002 + r * math.sin(math.pi * s / steps), z)) for s in range(steps + 1)]
                    for z in (CASING_BOTTOM + 0.02, WATER_TABLE + 0.25)]
            for i in range(steps):
                bm.faces.new((rows[0][i], rows[0][i + 1], rows[1][i + 1], rows[1][i]))
            bm.faces.new(rows[1])
        self.standing_water = self.below(self.make.mesh('Well water', build, materials.water('Well water', glow=0.05), smooth=True, parent=False))

    def footing(self):
        """Section through the front footing and the apron."""
        front = CUT_Y - 0.015
        back = CUT_Y + 0.05
        corner_x = tower.HALF * (math.cos(tower.TOWER_TURN) + math.sin(tower.TOWER_TURN))
        self.tower_section.append(self.make.box('Footing', (corner_x - 0.6, front, -1.55), (corner_x + 0.6, back, -1.18), self.make.concrete, 0.01, parent=False))
        self.tower_section.append(self.make.box('Footing column', (corner_x - 0.15, front, -1.18), (corner_x + 0.15, back, -0.12), self.make.concrete, 0.01, parent=False))
        self.tower_section.append(self.make.box('Apron section', (-2.10, front, -0.12), (2.24, back, tower.SLAB_TOP), self.make.concrete, 0.004, parent=False))

    def build(self):
        """Builds the underground part."""
        self.casing()
        self.drill_bit()
        self.pump()
        self.well_water()
        self.footing()
        return self
