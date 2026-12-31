"""Builds the water tower scene and renders frames of the animation.

Usage:
    Blender -b --factory-startup --python blender/build_scene.py -- --out FOLDER [--frames 0-120]
"""
import argparse
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import animation  # noqa: E402
import borehole  # noqa: E402
import landscape  # noqa: E402
import tower  # noqa: E402


def use_gpu():
    """Turns on Metal rendering."""
    preferences = bpy.context.preferences.addons['cycles'].preferences
    preferences.compute_device_type = 'METAL'
    preferences.get_devices()
    for device in preferences.devices:
        device.use = device.type == 'METAL'


def setup_render(width, height, samples):
    """Cycles settings tuned for clean, fast frames."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'GPU'
    scene.cycles.samples = samples
    scene.cycles.adaptive_threshold = 0.012
    scene.cycles.use_denoising = True
    # Guiding the denoiser with clean colour and relief keeps the surface texture.
    scene.cycles.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    scene.cycles.denoising_prefilter = 'ACCURATE'
    scene.cycles.max_bounces = 7
    scene.cycles.transparent_max_bounces = 128
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'


def add_camera():
    """Eye-level view matching the design picture, with straight verticals."""
    data = bpy.data.cameras.new('Camera')
    camera = bpy.data.objects.new('Camera', data)
    bpy.context.scene.collection.objects.link(camera)
    bpy.context.scene.camera = camera
    camera.location = (-0.15, -14.2, 1.95)
    camera.rotation_euler = (1.5708, 0, 0)
    data.sensor_fit = 'VERTICAL'
    data.sensor_height = 36
    data.lens = 41
    data.shift_y = 0.185
    return camera


def build(subject_shift):
    """Clears the default scene, builds everything and animates it."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    use_gpu()
    built = tower.TowerBuilder().build()
    landscape.build()
    well = borehole.Borehole(built).build()
    camera = add_camera()
    animation.animate(camera, built, well, subject_shift)
    return camera, built, well


def parse_arguments():
    """Reads the options that follow the double dash."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, help='folder for the frames')
    parser.add_argument('--size', default='1600x900')
    parser.add_argument('--percent', type=int, default=100)
    parser.add_argument('--samples', type=int, default=48)
    parser.add_argument('--frames', default='all', help='picture numbers, for example 0,30,60 or 0-120; 142.25 lies between two pictures')
    parser.add_argument('--format', default='PNG', choices=['PNG', 'AVIF', 'WEBP'])
    parser.add_argument('--quality', type=int, default=60)
    parser.add_argument('--shift', type=float, default=0.0, help='moves the subject sideways, as a share of the frame')
    parser.add_argument('--labels', help='write the label positions to this JSON file')
    parser.add_argument('--save', help='also write the .blend file here')
    return parser.parse_args(sys.argv[sys.argv.index('--') + 1:])


def main():
    """Builds the scene and renders the requested frames."""
    options = parse_arguments()
    parts = build(options.shift)
    width, height = (int(v) for v in options.size.split('x'))
    setup_render(width, height, options.samples)
    scene = bpy.context.scene
    scene.render.resolution_percentage = options.percent
    scene.render.image_settings.file_format = options.format
    scene.render.image_settings.quality = options.quality
    if options.labels:
        animation.export_labels(*parts, options.labels)
    if options.save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(options.save))
    times = animation.picture_times()
    if options.frames == 'all':
        frames = range(len(times))
    elif '-' in options.frames:
        first, last = (int(v) for v in options.frames.split('-'))
        frames = range(first, last + 1)
    else:
        frames = [float(v) if '.' in v else int(v) for v in options.frames.split(',')]
    for frame in frames:
        path = os.path.join(options.out, f'{animation.picture_name(frame)}.{options.format.lower()}')
        if os.path.exists(path):
            continue  # lets an interrupted render continue where it stopped
        whole = int(frame)
        time = times[whole] + (times[min(whole + 1, len(times) - 1)] - times[whole]) * (frame - whole)
        scene.frame_set(int(time), subframe=time % 1)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
