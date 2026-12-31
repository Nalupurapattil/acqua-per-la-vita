# Acqua per la vita

Website for a well project in Kambèlè, Cameroon. Plain HTML, CSS and JavaScript, no build step.

- `index.html`, `assets/`: version 1.
- `v2/`: version 2, with the 3D film of the well. It shares photos and fonts with `assets/`.
- `v3/`: version 3. Version 1 with the project details and, under the scroll animation, a player for the film of the tank. It runs on version 1's styles and script (`assets/`) and adds its own `style.css` and `player.js`.
- `blender/`: scripts that build the 3D model and render its pictures.
- `video/`: scripts that turn the pictures into the film.

## View it locally

    python3 video/serve.py

Then open `http://localhost:4173/` (version 1) `http://localhost:4173/v2/` (version 2) or `http://localhost:4173/v3/` (version 3).

## Make the film again

Needs a Mac with macOS 15.4 or later, Blender 5.3 and Xcode's command line tools. FOLDER is any place for the working files.

1. Render the pictures (`wide` for desktop, `tall` for phones). An interrupted render continues where it stopped.

       Blender -b --factory-startup --python blender/build_scene.py -- --out FOLDER/wide --size 1920x1080 --samples 32 --shift -0.12 --labels FOLDER/wide-labels.json
       Blender -b --factory-startup --python blender/build_scene.py -- --out FOLDER/tall --size 810x1440 --samples 32 --labels FOLDER/tall-labels.json

2. Render the running tap in real time.

       Blender -b --factory-startup --python blender/render_tap.py -- --out FOLDER/tap-wide --size 1920x1080 --shift -0.12
       Blender -b --factory-startup --python blender/render_tap.py -- --out FOLDER/tap-tall --size 810x1440
       python3 video/join_tap.py FOLDER/tap-wide
       python3 video/join_tap.py FOLDER/tap-tall

3. If the camera path changed, measure its movement again.

       python3 video/measure_motion.py FOLDER/tall video/motion.json

4. Plan the film (pace, pauses, labels) and build it, here for desktop.

       python3 video/plan_film.py FOLDER/wide FOLDER/tap-wide FOLDER/wide-labels.json FOLDER/wide-plan.txt v2/film/wide.json
       swiftc -O video/MakeFilm.swift -o FOLDER/make-film
       FOLDER/make-film FOLDER/wide-plan.txt 1920 1080 hevc 4 v2/film/wide-hevc.mp4 h264 6 v2/film/wide-h264.mp4

   Version 3 uses the same pictures without the drilling: add `tank` at the end of the `plan_film.py` command and write to `v3/film/`. Where parts fall fast, extra pictures in between keep the edges clean, for example `--frames 142.25,142.5,142.75`; the plan picks them up by itself. Version 3 has them for pictures 142 to 162.

5. Raise `FILM_VERSION` in `v2/main.js`, or in `v3/player.js` together with the film's `?v=` in `v3/index.html`, so browsers fetch the new film.

The model is an illustration based on the project drawings, not the final design. Ground layers and drilling depth are indicative.
