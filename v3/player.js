/**
 * Acqua per la vita, version 3: the player of the tank film. Everything else on
 * the page runs on ../assets/main.js, shared with version 1.
 *
 * The film starts every time the reader scrolls to it, plays once and rests on its
 * last picture. A film the reader has paused stays paused.
 * Part names and the steps under the player follow the video's clock, using the
 * timing file written by video/plan_film.py.
 */
(() => {
  'use strict';

  /** Changes with every new version of the film; keep it equal to ?v= in index.html. */
  const FILM_VERSION = 2;
  /** Share of the picture that must be on screen for the film to start by itself. */
  const START_SHARE = 0.6;
  /** Below this share the film pauses. */
  const STOP_SHARE = 0.15;
  /** Connecting line of a label plus a margin, in pixels (line widths are in style.css). */
  const LABEL_REACH = { wide: 50, tall: 32 };
  /** Smallest distance of a label from the top and bottom edge, in pixels. */
  const LABEL_EDGE = 22;

  const find = (selector) => document.querySelector(selector);
  const findAll = (selector) => [...document.querySelectorAll(selector)];
  const clamp = (value, low = 0, high = 1) => Math.min(high, Math.max(low, value));

  const player = find('.player');
  const screenBox = find('.screen');
  const film = find('.film');
  const seek = find('.seek input');
  const steps = findAll('.steps li').map((item) => ({ item, button: item.querySelector('button'), bar: item.querySelector('i') }));
  const tags = findAll('.tag').map((element) => ({
    element,
    name: element.firstElementChild,
    point: element.dataset.point,
    ranges: element.dataset.show.split(' ').map((range) => range.split('-').map(Number)),
  }));
  const narrow = matchMedia('(max-width: 760px)');
  const prefersStill = matchMedia('(prefers-reduced-motion: reduce)').matches;

  let timing = null;
  let loaded = false;
  // People who asked for less motion or less data start the film themselves.
  let pausedByReader = prefersStill || Boolean(navigator.connection?.saveData);

  // The browser's own controls stay in the markup for visitors without JavaScript.
  film.controls = false;
  showPoster();

  /** Shows the first picture until the film starts, or the finished tower if the reader has to start it. */
  function showPoster() {
    film.poster = `film/${narrow.matches ? 'tall' : 'wide'}-${pausedByReader ? 'poster' : 'start'}.avif?v=${FILM_VERSION}`;
  }

  /** Fetches the timing file and, unless it is unwanted, the film. */
  function load() {
    const shape = narrow.matches ? 'tall' : 'wide';
    loaded = true;
    timing = null;
    if (!pausedByReader) film.preload = 'auto';
    film.load();
    fetch(`film/${shape}.json?v=${FILM_VERSION}`).then((response) => response.json()).then((data) => {
      timing = { ...data, shape };
      seek.max = data.duration;
      find('.total').textContent = clock(data.duration);
      showMoment(film.currentTime);
    }).catch(() => { /* Without the timing file the film still plays, only without names and steps. */ });
  }

  /** Changes to the film for the new screen shape and goes on from the same moment. */
  function changeShape() {
    showPoster();
    if (!loaded) return;
    const moment = film.currentTime;
    const wasPlaying = !film.paused;
    load();
    if (moment) film.currentTime = moment;
    if (wasPlaying) play();
  }

  /** Starts the film; power saving can forbid it, and the play button then stays. */
  function play() {
    // A jump from the menu can arrive here first; loading later would stop the film again.
    if (!loaded) load();
    film.play().catch(showState);
  }

  /** Answers the play button and a click on the picture. */
  function toggle() {
    pausedByReader = !film.paused && !film.ended;
    if (pausedByReader) film.pause();
    else play();
  }

  /** Jumps to a moment, in seconds. */
  function goTo(seconds) {
    film.currentTime = seconds;
    showMoment(seconds);
  }

  /** Keeps the button in line with what the film is doing. */
  function showState() {
    player.classList.toggle('playing', !film.paused && !film.ended);
    player.classList.toggle('ended', film.ended);
  }

  /** Writes seconds as minutes and seconds. */
  function clock(seconds) {
    const whole = Math.floor(seconds);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
  }

  /** Shows the position, step and part names that belong to a moment of the film. */
  function showMoment(seconds) {
    if (!timing) return;
    const { starts, duration, rate, pictures } = timing;
    seek.value = seconds;
    seek.setAttribute('aria-valuetext', clock(seconds));
    seek.style.setProperty('--done', `${clamp(seconds / duration) * 100}%`);
    find('.now').textContent = clock(seconds);
    const begun = seconds > 0;
    steps.forEach(({ item, bar }, index) => {
      const end = starts[index + 1] ?? duration;
      item.classList.toggle('on', begun && seconds >= starts[index] && (seconds < end || end === duration));
      bar.style.setProperty('--done', clamp((seconds - starts[index]) / (end - starts[index])));
    });
    // The timing file says which rendered picture is on screen; names are tied to pictures.
    const sample = Math.min(seconds * rate, pictures.length - 1);
    const before = pictures[Math.floor(sample)];
    const after = pictures[Math.min(Math.floor(sample) + 1, pictures.length - 1)];
    // Across a dissolve the picture number jumps, so there is nothing in between.
    const jump = after - before > 20;
    placeTags(jump ? before : before + (after - before) * (sample % 1));
  }

  /** Places the part names on top of the film. */
  function placeTags(picture) {
    const width = film.clientWidth;
    const height = film.clientHeight;
    const [ratioX, ratioY] = timing.shape === 'tall' ? [9, 16] : [16, 9];
    // Same arithmetic as object-fit: cover, with the crop set by object-position.
    const scale = Math.max(width / ratioX, height / ratioY);
    const [cropX, cropY] = getComputedStyle(film).objectPosition.split(' ').map((part) => parseFloat(part) / 100);
    const box = { width: ratioX * scale, height: ratioY * scale };
    box.x = (width - box.width) * cropX;
    box.y = (height - box.height) * cropY;
    const whole = Math.floor(picture);
    for (const { element, name, point, ranges } of tags) {
      const track = timing.points[point];
      const here = track[whole];
      const next = track[Math.min(whole + 1, track.length - 1)];
      const x = box.x + (here[0] + (next[0] - here[0]) * (picture - whole)) * box.width;
      const y = box.y + (here[1] + (next[1] - here[1]) * (picture - whole)) * box.height;
      // A name only shows while its part is really in the picture and the film has begun.
      const visible = film.currentTime > 0 && x >= 0 && x <= width && y >= LABEL_EDGE && y <= height - LABEL_EDGE
        && ranges.some(([from, to]) => picture >= from && picture <= to);
      element.classList.toggle('on', visible);
      if (!visible) continue;
      // Near the right edge a name moves to the other side of its dot.
      element.classList.toggle('tag-left', x > width - name.offsetWidth - LABEL_REACH[timing.shape]);
      element.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  }

  let nextPicture = 0;

  /** Follows every picture while the film runs; older browsers use the screen refresh. */
  function follow() {
    if (film.requestVideoFrameCallback) {
      film.cancelVideoFrameCallback(nextPicture);
      nextPicture = film.requestVideoFrameCallback((now, frame) => {
        showMoment(frame.mediaTime);
        follow();
      });
      return;
    }
    cancelAnimationFrame(nextPicture);
    nextPicture = requestAnimationFrame(() => {
      showMoment(film.currentTime);
      if (!film.paused) follow();
    });
  }

  film.addEventListener('play', () => { showState(); follow(); });
  film.addEventListener('pause', showState);
  film.addEventListener('ended', () => { showState(); showMoment(timing?.duration ?? 0); });
  film.addEventListener('seeked', () => { showState(); showMoment(film.currentTime); });
  film.addEventListener('click', toggle);
  find('.play').addEventListener('click', toggle);
  seek.addEventListener('input', () => goTo(Number(seek.value)));
  steps.forEach(({ button }, index) => button.addEventListener('click', () => {
    if (!timing) return;
    pausedByReader = false;
    goTo(timing.starts[index] + 0.02);
    play();
    // On phones the list is below the picture: bring the picture back.
    if (screenBox.getBoundingClientRect().top < 0) screenBox.scrollIntoView({ block: 'center', behavior: prefersStill ? 'auto' : 'smooth' });
  }));

  const fullButton = find('.full');
  // iPhones only allow the video itself to fill the screen, not the whole player.
  if (!player.requestFullscreen && !film.webkitEnterFullscreen) fullButton.hidden = true;
  fullButton.addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (player.requestFullscreen) player.requestFullscreen().catch(() => { /* Refused by the browser: the film stays where it is. */ });
    else film.webkitEnterFullscreen();
  });

  narrow.addEventListener('change', changeShape);
  addEventListener('resize', () => showMoment(film.currentTime));

  // The download starts shortly before the film is needed.
  new IntersectionObserver((entries, observer) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    if (!loaded) load();
  }, { rootMargin: '1500px 0px' }).observe(player);

  new IntersectionObserver((entries) => {
    // A fast scroll reports several positions at once; the last one counts.
    const share = entries[entries.length - 1].intersectionRatio;
    if (share < STOP_SHARE) {
      film.pause();
      // A finished film starts over the next time the reader comes by.
      if (film.ended) film.currentTime = 0;
    } else if (share >= START_SHARE && film.paused && !film.ended && !pausedByReader) {
      play();
    }
  }, { threshold: [0, STOP_SHARE, START_SHARE] }).observe(screenBox);
})();
