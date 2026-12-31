# Acqua per la vita

Website for a well project in Kambèlè, Cameroon. Plain HTML, CSS and JavaScript, no build step.

- `index.html`, `assets/`: version 1.
- `v2/`: version 2, with the 3D film of the well. It shares photos and fonts with `assets/`.
- `blender/`: scripts that build the 3D model and render the film.

## View it locally

    python3 -m http.server 4173

Then open `http://localhost:4173/` (version 1) or `http://localhost:4173/v2/` (version 2).

## Render the film again

Needs Blender 5.3. Frames go to a folder as PNG, then have to be converted to AVIF in `v2/frames/`.

    Blender -b --factory-startup --python blender/build_scene.py -- --out FOLDER --size 1920x1080 --samples 32 --shift -0.12 --labels v2/frames/wide.json
    Blender -b --factory-startup --python blender/build_scene.py -- --out FOLDER --size 810x1440 --samples 32 --labels v2/frames/tall.json

The model is an illustration based on the project drawings, not the final design. Ground layers and drilling depth are indicative.
