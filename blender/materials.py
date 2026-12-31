"""Procedural materials for the water tower scene.

Every material is generated from noise, so the model needs no texture files.
All ground-level materials share the "SectionClip" node group, which hides
whatever stands on the camera side of a moving plane. Animating that one value
slices the landscape open and shows the borehole.
"""
import bpy

BLUE_PAINT = (0.0065, 0.030, 0.088, 1)
TANK_BLUE = (0.004, 0.026, 0.078, 1)
LATERITE = (0.265, 0.070, 0.024, 1)
LATERITE_DARK = (0.170, 0.036, 0.013, 1)
HAZE = (0.62, 0.72, 0.84, 1)


class Nodes:
    """Small helper that keeps node-building code short and readable."""

    def __init__(self, tree):
        self.tree = tree

    def add(self, kind, inputs=None, **props):
        """Adds a node, sets its properties and connects or fills its inputs."""
        node = self.tree.nodes.new(kind)
        for key, value in props.items():
            setattr(node, key, value)
        for key, value in (inputs or {}).items():
            socket = node.inputs[key]
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = value
        return node

    def math(self, operation, a, b=0.0, clamp=False):
        """Returns the output socket of a math node."""
        return self.add('ShaderNodeMath', {0: a, 1: b}, operation=operation, use_clamp=clamp).outputs[0]

    def noise(self, vector, scale, detail=6.0, rough=0.55):
        """Returns the factor of a noise texture."""
        return self.add('ShaderNodeTexNoise', {'Vector': vector, 'Scale': scale, 'Detail': detail,
                                               'Roughness': rough}).outputs[0]

    def remap(self, value, low, high, to_low=0.0, to_high=1.0, smooth=True):
        """Maps a value range to another one, clamped."""
        return self.add('ShaderNodeMapRange', {'Value': value, 'From Min': low, 'From Max': high,
                                               'To Min': to_low, 'To Max': to_high},
                        interpolation_type='SMOOTHSTEP' if smooth else 'LINEAR').outputs['Result']

    def mix(self, factor, a, b, blend='MIX'):
        """Mixes two colours."""
        node = self.add('ShaderNodeMix', data_type='RGBA', blend_type=blend)
        for index, value in ((0, factor), (6, a), (7, b)):
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, node.inputs[index])
            else:
                node.inputs[index].default_value = value
        return node.outputs[2]

    def bump(self, height, strength, distance, base=None):
        """Turns a height value into a surface normal, on top of another one."""
        inputs = {'Height': height, 'Strength': strength, 'Distance': distance}
        if base:
            inputs['Normal'] = base
        return self.add('ShaderNodeBump', inputs).outputs[0]

    def voronoi(self, vector, scale, feature='F1'):
        """Returns the distance output of a cell texture."""
        return self.add('ShaderNodeTexVoronoi', {'Vector': vector, 'Scale': scale}, feature=feature).outputs['Distance']

    def stretch(self, vector, scale):
        """Scales the coordinates, for streaks and boards."""
        return self.add('ShaderNodeMapping', {'Vector': vector, 'Scale': scale}).outputs[0]

    def world(self):
        """Returns (position, height above ground, how much the face looks up)."""
        geometry = self.add('ShaderNodeNewGeometry')
        height = self.add('ShaderNodeSeparateXYZ', {0: geometry.outputs['Position']}).outputs[2]
        up = self.add('ShaderNodeSeparateXYZ', {0: geometry.outputs['True Normal']}).outputs[2]
        return geometry.outputs['Position'], height, up

    def edges(self, radius):
        """Returns 1 on sharp edges, where paint and concrete wear first."""
        soft = self.add('ShaderNodeBevel', {'Radius': radius}, samples=6).outputs[0]
        flat = self.add('ShaderNodeNewGeometry').outputs['True Normal']
        same = self.add('ShaderNodeVectorMath', {0: soft, 1: flat}, operation='DOT_PRODUCT').outputs['Value']
        return self.remap(same, 0.99, 0.86)


def section_clip_group():
    """Node group: transparent where world Y is nearer the camera than the cut."""
    group = bpy.data.node_groups.get('SectionClip')
    if group:
        return group
    group = bpy.data.node_groups.new('SectionClip', 'ShaderNodeTree')
    group.interface.new_socket('Shader', in_out='INPUT', socket_type='NodeSocketShader')
    group.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    n = Nodes(group)
    enter = n.add('NodeGroupInput')
    leave = n.add('NodeGroupOutput')
    cut = n.add('ShaderNodeValue', name='CutY')
    cut.outputs[0].default_value = -500
    world = n.add('ShaderNodeSeparateXYZ', {0: n.add('ShaderNodeNewGeometry').outputs['Position']})
    hidden = n.math('LESS_THAN', world.outputs[1], cut.outputs[0])
    mixed = n.add('ShaderNodeMixShader', {0: hidden, 1: enter.outputs[0],
                                          2: n.add('ShaderNodeBsdfTransparent').outputs[0]})
    group.links.new(mixed.outputs[0], leave.inputs[0])
    return group


def new_material(name):
    """Creates an empty material and returns (material, Nodes, output node)."""
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.node_tree.nodes.clear()
    n = Nodes(material.node_tree)
    return material, n, n.add('ShaderNodeOutputMaterial')


def finish(n, output, shader, clip=False, haze=False):
    """Connects a shader to the output, adding distance haze and the section cut."""
    if haze:
        distance = n.add('ShaderNodeCameraData').outputs['View Distance']
        amount = n.math('SUBTRACT', 1.0, n.math('EXPONENT', n.math('DIVIDE', distance, -420.0)))
        air = n.add('ShaderNodeEmission', {'Color': HAZE, 'Strength': 0.75})
        shader = n.add('ShaderNodeMixShader', {0: amount, 1: shader, 2: air.outputs[0]}).outputs[0]
    if clip:
        group = n.add('ShaderNodeGroup', node_tree=section_clip_group())
        n.tree.links.new(shader, group.inputs[0])
        shader = group.outputs[0]
    n.tree.links.new(shader, output.inputs['Surface'])


def fade_node(n, solid, name, strength):
    """Lets a surface turn see-through when the named value goes from 0 to 1.

    Glancing angles stay visible, so the object keeps its outline.
    """
    edge = n.add('ShaderNodeLayerWeight', {'Blend': 0.35}).outputs['Facing']
    value = n.add('ShaderNodeValue', name=name)
    value.outputs[0].default_value = 0.0
    fade = n.math('MULTIPLY', value.outputs[0], n.remap(edge, 0.15, 0.95, strength, strength * 0.3))
    clear = n.add('ShaderNodeBsdfTransparent', {'Color': (0.90, 0.95, 1.0, 1)})
    return n.add('ShaderNodeMixShader', {0: fade, 1: solid, 2: clear.outputs[0]}).outputs[0]


def painted_plaster(name='Painted plaster', see_through=False):
    """Blue paint on rough render: chipped edges, rain streaks and a little red splash."""
    material, n, out = new_material(name)
    local = n.add('ShaderNodeTexCoord').outputs['Object']
    _, height, _ = n.world()
    broad = n.noise(local, 1.1, 8, 0.62)
    trowel = n.noise(n.stretch(local, (1, 1, 1.7)), 6.0, 10, 0.68)
    grains = n.voronoi(local, 95)
    sand = n.noise(local, 150, 4, 0.7)
    streaks = n.noise(n.stretch(local, (9, 9, 0.35)), 1.6, 8, 0.65)
    # Paint: sun-faded patches, then pale chalky wear on the high grains.
    colour = n.mix(n.remap(broad, 0.32, 0.70), BLUE_PAINT, (0.016, 0.060, 0.150, 1))
    colour = n.mix(n.remap(streaks, 0.52, 0.74, 0, 0.55), colour, (0.055, 0.090, 0.135, 1))
    colour = n.mix(n.remap(streaks, 0.44, 0.30, 0, 0.55), colour, (0.004, 0.014, 0.036, 1))
    colour = n.mix(n.remap(grains, 0.30, 0.08, 0, 0.22), colour, (0.060, 0.110, 0.190, 1))
    # Chips show the grey render under the paint, mostly along the edges.
    chipping = n.math('ADD', n.noise(local, 13, 12, 0.74), n.math('MULTIPLY', n.edges(0.03), 0.20))
    chip = n.remap(chipping, 0.715, 0.735)
    colour = n.mix(chip, colour, n.mix(trowel, (0.17, 0.145, 0.12, 1), (0.36, 0.32, 0.27, 1)))
    # Rain throws red earth against the foot of the wall.
    splash = n.math('ADD', n.math('MULTIPLY', n.noise(local, 26, 8, 0.75), 0.75), n.math('MULTIPLY', trowel, 0.5))
    dust = n.math('MULTIPLY', n.remap(height, 0.75, 0.05), n.remap(splash, 0.46, 0.74))
    colour = n.mix(n.math('MULTIPLY', dust, 0.55), colour, (0.235, 0.080, 0.036, 1))
    relief = n.math('ADD', n.math('MULTIPLY', trowel, 0.55), n.math('MULTIPLY', n.remap(grains, 0.45, 0.05), 0.06))
    relief = n.math('ADD', relief, n.math('MULTIPLY', sand, 0.10))
    relief = n.math('SUBTRACT', relief, n.math('MULTIPLY', chip, 0.30))
    rough = n.math('ADD', n.remap(trowel, 0.3, 0.7, 0.46, 0.72), n.math('MULTIPLY', n.math('MAXIMUM', chip, dust), 0.25), clamp=True)
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': rough,
                                              'Specular IOR Level': 0.4, 'Normal': n.bump(relief, 0.70, 0.018)})
    shader = fade_node(n, bsdf.outputs[0], 'XRay', 0.72) if see_through else bsdf.outputs[0]
    finish(n, out, shader)
    return material


def raw_concrete(name='Raw concrete', stain=0.35, clip=False):
    """Board-marked concrete with air holes, aggregate, streaks and worn edges."""
    material, n, out = new_material(name)
    position, _, up = n.world()
    local = n.add('ShaderNodeTexCoord').outputs['Object']
    flat = n.remap(up, 0.4, 0.8)
    broad = n.noise(position, 0.9, 9, 0.64)
    fine = n.noise(position, 15, 12, 0.74)
    sand = n.noise(position, 120, 4, 0.75)
    # Formwork: boards leave a line every 12 cm and a slightly different tone.
    board = n.math('DIVIDE', n.add('ShaderNodeSeparateXYZ', {0: local}).outputs[2], 0.118)
    seam = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('FRACT', n.math('ADD', board, 100.35)), 0.5))
    seam = n.math('MULTIPLY', n.remap(seam, 0.020, 0.004), n.math('SUBTRACT', 1.0, flat))
    tone = n.add('ShaderNodeTexWhiteNoise', {'W': n.math('FLOOR', n.math('ADD', board, 100.85))}, noise_dimensions='1D').outputs[0]
    wood = n.noise(n.stretch(local, (1.2, 1.2, 38)), 2.2, 7, 0.65)
    # Air holes of two sizes, only here and there.
    holes = n.math('MAXIMUM', n.math('MULTIPLY', n.remap(n.voronoi(position, 27), 0.13, 0.06), n.remap(n.noise(position, 3.1, 3), 0.50, 0.60)),
                   n.math('MULTIPLY', n.remap(n.voronoi(position, 64), 0.15, 0.07), n.remap(n.noise(position, 5.3, 3), 0.46, 0.58)))
    speck = n.add('ShaderNodeSeparateXYZ', {0: n.add('ShaderNodeTexVoronoi', {'Vector': position, 'Scale': 78}).outputs[1]}).outputs[0]
    colour = n.mix(n.remap(broad, 0.30, 0.70), (0.200, 0.178, 0.150, 1), (0.390, 0.352, 0.300, 1))
    colour = n.mix(n.math('MULTIPLY', n.math('SUBTRACT', 1.0, flat), n.math('MULTIPLY', tone, 0.32)), colour, (0.170, 0.155, 0.135, 1))
    colour = n.mix(n.remap(fine, 0.42, 0.72, 0, 0.55), colour, (0.155, 0.138, 0.115, 1))
    colour = n.mix(n.remap(speck, 0.72, 0.95, 0, 0.45), colour, (0.47, 0.43, 0.38, 1))
    streaks = n.noise(n.stretch(position, (8, 8, 0.5)), 1.4, 8, 0.66)
    colour = n.mix(n.math('MULTIPLY', n.remap(streaks, 0.52, 0.72, 0, 0.6), n.math('SUBTRACT', 1.0, flat)), colour, (0.085, 0.075, 0.062, 1))
    dusty = n.math('ADD', n.math('MULTIPLY', n.noise(position, 1.5, 11, 0.72), 0.7), n.math('MULTIPLY', fine, 0.3))
    colour = n.mix(n.remap(dusty, 0.47, 0.64, 0, stain * 1.5), colour, (0.300, 0.115, 0.052, 1))
    colour = n.mix(n.math('MULTIPLY', n.edges(0.025), n.remap(fine, 0.40, 0.60, 0, 0.7)), colour, (0.44, 0.40, 0.35, 1))
    colour = n.mix(n.math('MULTIPLY', n.math('MAXIMUM', holes, seam), 0.75), colour, (0.055, 0.045, 0.036, 1))
    relief = n.math('ADD', n.math('MULTIPLY', fine, 0.45), n.math('MULTIPLY', sand, 0.16))
    relief = n.math('ADD', relief, n.math('MULTIPLY', n.math('MULTIPLY', wood, 0.22), n.math('SUBTRACT', 1.0, flat)))
    relief = n.math('SUBTRACT', relief, n.math('ADD', n.math('MULTIPLY', holes, 0.55), n.math('MULTIPLY', seam, 0.25)))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': n.remap(fine, 0.3, 0.7, 0.74, 0.95),
                                              'Normal': n.bump(relief, 0.9, 0.018)})
    finish(n, out, bsdf.outputs[0], clip=clip)
    return material


def simple(name, colour, roughness, metallic=0.0, wear=0.12, clip=False, rust=0.0):
    """Paint, plastic or metal with scratches, settled dust and optional rust."""
    material, n, out = new_material(name)
    position, _, up = n.world()
    local = n.add('ShaderNodeTexCoord').outputs['Object']
    smudge = n.noise(local, 6, 9, 0.70)
    peel = n.noise(local, 170, 3, 0.5)
    scratch = n.remap(n.noise(n.stretch(local, (60, 60, 2.5)), 1.8, 6, 0.7), 0.63, 0.70)
    settled = n.math('MULTIPLY', n.remap(up, 0.25, 0.95, 0.35, 1.0), n.remap(smudge, 0.40, 0.68))
    base = n.mix(n.math('MULTIPLY', scratch, 0.25), colour, tuple(min(1, c * 1.7 + 0.04) for c in colour[:3]) + (1,))
    base = n.mix(n.math('MULTIPLY', settled, min(1.0, wear * 2.6)), base, (0.29, 0.135, 0.070, 1))
    metal, rough = metallic, n.remap(smudge, 0.3, 0.72, roughness * 0.75, min(1, roughness * 1.5))
    relief = n.math('ADD', n.math('MULTIPLY', peel, 0.25), n.math('MULTIPLY', smudge, 0.4))
    if rust:
        spots = n.math('ADD', n.noise(local, 24, 12, 0.76), n.math('MULTIPLY', n.edges(0.012), 0.10 * rust))
        spots = n.remap(spots, 0.735 - 0.05 * rust, 0.765 - 0.05 * rust)
        rusty = n.mix(n.noise(local, 60, 6, 0.7), (0.075, 0.022, 0.008, 1), (0.300, 0.105, 0.030, 1))
        base = n.mix(spots, base, rusty)
        rough = n.math('ADD', rough, n.math('MULTIPLY', spots, 0.5), clamp=True)
        metal = n.math('MULTIPLY', metallic, n.math('SUBTRACT', 1.0, spots))
        relief = n.math('SUBTRACT', relief, n.math('MULTIPLY', spots, 0.3))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': base, 'Metallic': metal, 'Roughness': rough,
                                              'Normal': n.bump(relief, 0.25, 0.006)})
    finish(n, out, bsdf.outputs[0], clip=clip)
    return material


def tank_plastic():
    """Moulded polyethylene, chalky from the sun, dusty on top; its shell can fade."""
    material, n, out = new_material('Tank plastic')
    local = n.add('ShaderNodeTexCoord').outputs['Object']
    _, _, up = n.world()
    smudge = n.noise(local, 3.5, 10, 0.70)
    peel = n.noise(local, 85, 4, 0.55)
    streaks = n.noise(n.stretch(local, (11, 11, 0.5)), 1.5, 8, 0.66)
    colour = n.mix(n.remap(smudge, 0.35, 0.68), TANK_BLUE, (0.012, 0.055, 0.145, 1))
    colour = n.mix(n.remap(streaks, 0.53, 0.72, 0, 0.42), colour, (0.105, 0.120, 0.140, 1))
    scuff = n.remap(n.noise(n.stretch(local, (4, 4, 22)), 2.0, 9, 0.75), 0.66, 0.73)
    colour = n.mix(n.math('MULTIPLY', scuff, 0.40), colour, (0.150, 0.220, 0.320, 1))
    dust = n.math('MULTIPLY', n.remap(up, 0.15, 0.85), n.remap(n.noise(local, 9, 9, 0.72), 0.34, 0.62))
    colour = n.mix(n.math('MULTIPLY', dust, 0.40), colour, (0.310, 0.160, 0.090, 1))
    relief = n.math('ADD', n.math('MULTIPLY', peel, 0.30), n.math('MULTIPLY', smudge, 0.5))
    solid = n.add('ShaderNodeBsdfPrincipled', {
        'Base Color': colour, 'Roughness': n.math('ADD', n.remap(smudge, 0.3, 0.7, 0.27, 0.46), n.math('MULTIPLY', dust, 0.4), clamp=True),
        'Normal': n.bump(relief, 0.30, 0.010)})
    finish(n, out, fade_node(n, solid.outputs[0], 'XRay', 0.90))
    return material


def see_through_pipe():
    """Black pipe that turns to clear plastic, keeping its glossy reflections."""
    material, n, out = new_material('Clear pipe')
    solid = n.add('ShaderNodeBsdfPrincipled', {'Base Color': (0.012, 0.014, 0.018, 1), 'Roughness': 0.36})
    clear = n.add('ShaderNodeBsdfTransparent', {'Color': (0.93, 0.97, 1.0, 1)})
    gloss = n.add('ShaderNodeBsdfGlossy', {'Color': (1, 1, 1, 1), 'Roughness': 0.06})
    shine = n.math('MULTIPLY', n.add('ShaderNodeFresnel', {'IOR': 1.45}).outputs[0], 0.9)
    plastic = n.add('ShaderNodeMixShader', {0: shine, 1: clear.outputs[0], 2: gloss.outputs[0]})
    value = n.add('ShaderNodeValue', name='XRay')
    value.outputs[0].default_value = 0.0
    shader = n.add('ShaderNodeMixShader', {0: value.outputs[0], 1: solid.outputs[0], 2: plastic.outputs[0]})
    finish(n, out, shader.outputs[0])
    return material


def water(name, glow):
    """Clear blue water with small bubbles; a little glow keeps it visible in shade."""
    material, n, out = new_material(name)
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    ripple = n.noise(position, 7, 6, 0.6)
    swirl = n.noise(n.stretch(position, (14, 14, 3)), 2.0, 6, 0.6)
    bubbles = n.remap(n.voronoi(position, 70), 0.16, 0.08)
    tint = n.mix(n.remap(swirl, 0.35, 0.68), (0.020, 0.150, 0.290, 1), (0.050, 0.240, 0.390, 1))
    tint = n.mix(n.math('MULTIPLY', bubbles, 0.5), tint, (0.65, 0.82, 0.92, 1))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {
        'Base Color': tint, 'Roughness': 0.06, 'IOR': 1.33, 'Emission Color': tint, 'Emission Strength': glow,
        'Normal': n.bump(n.math('ADD', ripple, n.math('MULTIPLY', swirl, 0.6)), 0.35, 0.02)})
    clear = n.add('ShaderNodeBsdfTransparent', {'Color': (0.60, 0.83, 0.96, 1)})
    shader = n.add('ShaderNodeMixShader', {0: 0.22, 1: bsdf.outputs[0], 2: clear.outputs[0]})
    finish(n, out, shader.outputs[0])
    return material


def solar_cells():
    """Dark monocrystalline cells under glass with fine silver contacts."""
    material, n, out = new_material('Solar cells')
    local = n.add('ShaderNodeSeparateXYZ', {0: n.add('ShaderNodeTexCoord').outputs['Object']})

    def line(axis, size, width):
        cell = n.math('FRACT', n.math('ADD', n.math('DIVIDE', local.outputs[axis], size), 100.0))
        return n.math('GREATER_THAN', n.math('ABSOLUTE', n.math('SUBTRACT', cell, 0.5)), 0.5 - width)
    gaps = n.math('MAXIMUM', line(0, 0.158, 0.016), line(1, 0.158, 0.016))
    bars = n.math('MULTIPLY', line(0, 0.0395, 0.018), 0.35)
    colour = n.mix(n.math('MAXIMUM', gaps, bars), (0.004, 0.010, 0.032, 1), (0.30, 0.34, 0.40, 1))
    # Each cell has its own shade of blue, and wind leaves a film of red dust.
    cell = n.add('ShaderNodeVectorMath', {0: n.stretch(n.add('ShaderNodeTexCoord').outputs['Object'], (1 / 0.158, 1 / 0.158, 0))}, operation='FLOOR').outputs[0]
    shade = n.add('ShaderNodeTexWhiteNoise', {'Vector': cell}).outputs[0]
    colour = n.mix(n.math('MULTIPLY', shade, 0.35), colour, (0.012, 0.030, 0.080, 1))
    film = n.remap(n.noise(n.add('ShaderNodeTexCoord').outputs['Object'], 3.0, 11, 0.72), 0.42, 0.72, 0.03, 0.26)
    colour = n.mix(film, colour, (0.34, 0.20, 0.13, 1))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.22,
                                              'Coat Weight': 1.0, 'Coat Roughness': n.math('MULTIPLY', film, 0.7)})
    finish(n, out, bsdf.outputs[0])
    return material


def strata(ground_water_depth):
    """Vertical cut through laterite, clay, weathered rock and wet fissured rock."""
    material, n, out = new_material('Strata')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    axes = n.add('ShaderNodeSeparateXYZ', {0: position})
    wave = n.math('MULTIPLY', n.math('SUBTRACT', n.noise(position, 0.28, 6), 0.5), 2.6)
    depth = n.math('ADD', axes.outputs[2], wave)
    clods = n.noise(position, 3.2, 12, 0.68)
    grit = n.noise(position, 26, 8, 0.72)
    layered = n.add('ShaderNodeMapping', {'Vector': position, 'Scale': (0.35, 1, 3.4)}).outputs[0]
    beds = n.noise(layered, 1.5, 9, 0.6)
    stones = n.add('ShaderNodeTexVoronoi', {'Vector': position, 'Scale': 3.1})
    small = n.add('ShaderNodeTexVoronoi', {'Vector': position, 'Scale': 8.5})
    warped = n.add('ShaderNodeVectorMath', {0: position, 1: n.add('ShaderNodeTexNoise', {'Vector': position, 'Scale': 1.1, 'Detail': 5}).outputs[1]}, operation='ADD').outputs[0]
    cracks = n.add('ShaderNodeTexVoronoi', {'Vector': warped, 'Scale': 1.25}, feature='DISTANCE_TO_EDGE').outputs[0]

    laterite = n.mix(n.remap(clods, 0.32, 0.70), (0.20, 0.042, 0.014, 1), (0.40, 0.125, 0.045, 1))
    laterite = n.mix(n.remap(small.outputs[0], 0.24, 0.12, 0, 0.75), laterite, (0.16, 0.050, 0.022, 1))
    clay = n.mix(n.remap(beds, 0.32, 0.68), (0.30, 0.17, 0.085, 1), (0.50, 0.33, 0.19, 1))
    weathered = n.mix(n.remap(stones.outputs[0], 0.12, 0.50), (0.27, 0.225, 0.18, 1), (0.13, 0.095, 0.070, 1))
    weathered = n.mix(n.remap(clods, 0.45, 0.75, 0, 0.6), weathered, (0.33, 0.21, 0.125, 1))
    rock = n.mix(n.remap(clods, 0.3, 0.7), (0.050, 0.058, 0.070, 1), (0.125, 0.135, 0.150, 1))
    colour = n.mix(n.remap(depth, -3.0, -3.7), laterite, clay)
    colour = n.mix(n.remap(depth, -6.2, -7.1), colour, weathered)
    colour = n.mix(n.remap(depth, -9.8, -10.8), colour, rock)
    colour = n.mix(n.remap(grit, 0.5, 0.8, 0, 0.35), colour, (0.03, 0.015, 0.010, 1))

    # Pebbles in the red earth, roots of dark soil near the top, dust in the clay.
    pebble = n.add('ShaderNodeTexVoronoi', {'Vector': warped, 'Scale': 6.5})
    pebble_tone = n.add('ShaderNodeSeparateXYZ', {0: pebble.outputs[1]}).outputs[0]
    is_pebble = n.math('MULTIPLY', n.remap(pebble.outputs[0], 0.27, 0.21), n.math('GREATER_THAN', pebble_tone, 0.74))
    colour = n.mix(n.math('MULTIPLY', is_pebble, n.remap(depth, -7.0, -6.0, 0, 0.9)), colour, n.mix(grit, (0.20, 0.115, 0.075, 1), (0.40, 0.27, 0.19, 1)))
    topsoil = n.remap(n.math('ADD', axes.outputs[2], n.math('MULTIPLY', clods, 0.5)), -0.35, 0.10, 0, 0.75)
    colour = n.mix(topsoil, colour, (0.075, 0.026, 0.012, 1))
    dust = n.noise(position, 90, 5, 0.75)
    colour = n.mix(n.remap(dust, 0.52, 0.74, 0, 0.35), colour, (0.50, 0.30, 0.19, 1))

    wet = n.remap(depth, ground_water_depth + 0.6, ground_water_depth - 0.6)
    # Water shows as uneven seams: some fissures carry it, others stay dry.
    flowing = n.remap(n.noise(position, 0.75, 5), 0.38, 0.60)
    vein = n.math('MULTIPLY', n.math('MULTIPLY', n.remap(cracks, 0.034, 0.006), wet), flowing)
    damp = n.math('MULTIPLY', n.math('MULTIPLY', n.remap(cracks, 0.20, 0.02, 0, 0.55), wet), flowing)
    colour = n.mix(damp, colour, (0.008, 0.045, 0.110, 1))
    colour = n.mix(vein, colour, (0.018, 0.105, 0.180, 1))
    rocky = n.remap(depth, -6.0, -8.5)
    relief = n.math('ADD', n.math('MULTIPLY', clods, 1.2), n.math('MULTIPLY', grit, 0.40))
    relief = n.math('ADD', relief, n.math('ADD', n.math('MULTIPLY', is_pebble, 0.30), n.math('MULTIPLY', dust, 0.12)))
    relief = n.math('ADD', relief, n.math('MULTIPLY', n.remap(stones.outputs[0], 0.5, 0.1, 0, 0.6), rocky))
    relief = n.math('SUBTRACT', relief, n.math('MULTIPLY', n.remap(cracks, 0.05, 0.0, 0, 0.5), rocky))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {
        'Base Color': colour, 'Roughness': n.remap(wet, 0, 1, 0.92, 0.42),
        'Emission Color': (0.02, 0.14, 0.24, 1), 'Emission Strength': n.math('MULTIPLY', vein, 0.16),
        'Normal': n.bump(relief, 0.9, 0.10)})
    finish(n, out, bsdf.outputs[0])
    return material


def gravel():
    """Clean gravel packed around the casing."""
    material, n, out = new_material('Gravel')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    pebbles = n.add('ShaderNodeTexVoronoi', {'Vector': position, 'Scale': 24})
    tone = n.add('ShaderNodeSeparateXYZ', {0: pebbles.outputs[1]}).outputs[0]
    colour = n.mix(tone, (0.22, 0.19, 0.16, 1), (0.50, 0.46, 0.40, 1))
    colour = n.mix(n.remap(pebbles.outputs[0], 0.35, 0.6), colour, (0.06, 0.05, 0.04, 1))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.8,
                                              'Normal': n.bump(pebbles.outputs[0], -0.9, 0.03)})
    finish(n, out, bsdf.outputs[0])
    return material


def ground(clearing_radius=8.5):
    """Laterite earth around the tower, fading into grassy soil further out."""
    material, n, out = new_material('Laterite ground')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    broad = n.noise(position, 0.35, 9, 0.6)
    clods = n.noise(position, 5.5, 12, 0.68)
    grit = n.noise(position, 70, 8, 0.76)
    crumbs = n.voronoi(position, 42)
    stones = n.add('ShaderNodeTexVoronoi', {'Vector': position, 'Scale': 17, 'Randomness': 1.0}).outputs[0]
    colour = n.mix(n.remap(broad, 0.32, 0.68), LATERITE_DARK, LATERITE)
    colour = n.mix(n.remap(clods, 0.45, 0.72, 0, 0.75), colour, (0.42, 0.135, 0.055, 1))
    colour = n.mix(n.remap(grit, 0.5, 0.8, 0, 0.35), colour, (0.12, 0.028, 0.011, 1))
    distance = n.add('ShaderNodeVectorMath', {0: position}, operation='LENGTH').outputs['Value']
    ragged = n.math('ADD', distance, n.math('MULTIPLY', n.math('SUBTRACT', broad, 0.5), 11.0))
    colour = n.mix(n.remap(ragged, clearing_radius, clearing_radius + 9, 0, 0.85), colour, (0.145, 0.105, 0.040, 1))
    colour = n.mix(n.remap(distance, 45, 130, 0, 0.9), colour, (0.17, 0.165, 0.062, 1))
    relief = n.math('ADD', n.math('MULTIPLY', clods, 1.0), n.math('MULTIPLY', grit, 0.15))
    relief = n.math('ADD', relief, n.math('ADD', n.remap(stones, 0.20, 0.04, 0, 0.35), n.remap(crumbs, 0.35, 0.05, 0, 0.16)))
    colour = n.mix(n.remap(crumbs, 0.22, 0.10, 0, 0.35), colour, (0.46, 0.20, 0.10, 1))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.95,
                                              'Specular IOR Level': 0.2, 'Normal': n.bump(relief, 1.0, 0.11)})
    finish(n, out, bsdf.outputs[0], clip=True, haze=True)
    return material


def foliage(name, colour_a, colour_b, translucency=0.35):
    """Leaf or grass surface that glows a little when lit from behind."""
    material, n, out = new_material(name)
    seed = n.add('ShaderNodeObjectInfo').outputs['Random']
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    variation = n.math('ADD', n.math('MULTIPLY', seed, 0.6), n.math('MULTIPLY', n.noise(position, 0.6, 4), 0.6))
    colour = n.mix(n.remap(variation, 0.2, 0.95), colour_a, colour_b)
    front = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.62, 'Specular IOR Level': 0.25})
    back = n.add('ShaderNodeBsdfTranslucent', {'Color': colour})
    shader = n.add('ShaderNodeMixShader', {0: translucency, 1: front.outputs[0], 2: back.outputs[0]})
    finish(n, out, shader.outputs[0], clip=True, haze=True)
    return material


def bark():
    """Rough grey-brown bark."""
    material, n, out = new_material('Bark')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    ridges = n.noise(position, 12, 8, 0.7)
    colour = n.mix(ridges, (0.055, 0.038, 0.027, 1), (0.21, 0.155, 0.11, 1))
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.95,
                                              'Normal': n.bump(ridges, 0.8, 0.03)})
    finish(n, out, bsdf.outputs[0], clip=True, haze=True)
    return material


def stone():
    """Weathered pebble; every instance gets its own tone and a coat of red dust."""
    material, n, out = new_material('Stone')
    seed = n.add('ShaderNodeObjectInfo').outputs['Random']
    position, _, up = n.world()
    speckle = n.noise(position, 60, 9, 0.74)
    colour = n.mix(seed, (0.150, 0.075, 0.045, 1), (0.330, 0.250, 0.190, 1))
    colour = n.mix(n.remap(speckle, 0.42, 0.70, 0, 0.6), colour, (0.075, 0.045, 0.032, 1))
    colour = n.mix(n.remap(up, 0.9, -0.2, 0.15, 0.85), colour, LATERITE)
    bsdf = n.add('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': 0.88, 'Normal': n.bump(speckle, 0.8, 0.006)})
    finish(n, out, bsdf.outputs[0], clip=True)
    return material


def wet_film():
    """Thin water on concrete: darkens it and reflects the sky, ragged at the rim."""
    material, n, out = new_material('Wet film')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    local = n.add('ShaderNodeTexCoord').outputs['Object']
    distance = n.add('ShaderNodeVectorMath', {0: local}, operation='LENGTH').outputs['Value']
    ragged = n.math('ADD', distance, n.math('MULTIPLY', n.math('SUBTRACT', n.noise(position, 9, 9, 0.7), 0.5), 0.30))
    amount = n.remap(ragged, 0.44, 0.34)
    rings = n.add('ShaderNodeTexWave', {'Vector': local, 'Scale': 9.0, 'Distortion': 2.5}, wave_type='RINGS', rings_direction='Z').outputs[1]
    dark = n.add('ShaderNodeBsdfTransparent', {'Color': (0.74, 0.72, 0.70, 1)})
    gloss = n.add('ShaderNodeBsdfGlossy', {'Color': (1, 1, 1, 1), 'Roughness': 0.05, 'Normal': n.bump(rings, 0.25, 0.006)})
    # 'Facing' works from both sides of the sheet, unlike Fresnel.
    facing = n.add('ShaderNodeLayerWeight', {'Blend': 0.5}).outputs['Facing']
    shine = n.math('ADD', n.math('MULTIPLY', n.math('POWER', facing, 4.0), 0.6), 0.03)
    film = n.add('ShaderNodeMixShader', {0: shine, 1: dark.outputs[0], 2: gloss.outputs[0]})
    dry = n.add('ShaderNodeBsdfTransparent')
    shader = n.add('ShaderNodeMixShader', {0: amount, 1: dry.outputs[0], 2: film.outputs[0]})
    finish(n, out, shader.outputs[0])
    return material


def falling_water():
    """Clear falling water: mostly see-through, with bright sky reflections."""
    material, n, out = new_material('Falling water')
    position = n.add('ShaderNodeNewGeometry').outputs['Position']
    lumps = n.noise(n.stretch(position, (40, 40, 9)), 1.6, 5, 0.6)
    normal = n.bump(lumps, 0.8, 0.012)
    clear = n.add('ShaderNodeBsdfRefraction', {'Color': (0.90, 0.96, 1.0, 1), 'Roughness': 0.02, 'IOR': 1.33, 'Normal': normal})
    gloss = n.add('ShaderNodeBsdfGlossy', {'Color': (1, 1, 1, 1), 'Roughness': 0.05, 'Normal': normal})
    foam = n.add('ShaderNodeBsdfDiffuse', {'Color': (0.82, 0.90, 0.95, 1)})
    shine = n.math('ADD', n.add('ShaderNodeFresnel', {'IOR': 1.33, 'Normal': normal}).outputs[0], 0.12, clamp=True)
    body = n.add('ShaderNodeMixShader', {0: shine, 1: clear.outputs[0], 2: gloss.outputs[0]})
    shader = n.add('ShaderNodeMixShader', {0: n.remap(lumps, 0.40, 0.66, 0.18, 0.62), 1: body.outputs[0], 2: foam.outputs[0]})
    finish(n, out, shader.outputs[0])
    return material
