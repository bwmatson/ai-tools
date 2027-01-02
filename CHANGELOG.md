# Changelog

## Unreleased

- Removed photo-studio, photo-booth and packages/photo-core: they live in
  [deterministic-tools](https://github.com/bwmatson/deterministic-tools) now, with their history.

- photo-studio: a static React + TypeScript web app (`photo-studio/web`). Drag
  photos into a design template, zoom and pan each inside its frame without
  leaving it, export a PNG. Frames are found in the browser (a template's
  transparent windows, or its plain white areas); the user can also draw them.
  Based on `designs/Main.dc.html`. Host port 7710 (dev 7810).

- photo-booth: an Android photo-booth app (`photo-booth/`, Expo SDK 58, React
  Native 0.88) for the Magic Mirror booth and a Galaxy S24. Setup (template PNG
  with frame detection, countdown or manual mode, saved events with duplicate,
  saved SMTP accounts whose passwords stay in the Keystore, email subject and
  message); guest sessions (one photo per frame, review with pan, pinch, swap
  and single-frame retake, Skia composite); a persistent outbox that sends at
  once when online, queues offline, and parks permanent failures for the
  operator to fix without blocking the event; sessions survive restarts and
  are only ended by a confirmed Quit. SMTP is a local Kotlin module on Jakarta
  Mail. APKs build in Docker (`poe photo-booth-apk`,
  `poe photo-booth-dev-apk`; arm64 only), signed with its own key; `build-apk.sh --emulator`
  builds for an x86_64 emulator, which the app is tested on. Metro on 7720.

- photo-booth: a third capture mode, **Manual select** (the old Manual is now
  **Manual capture**; saved events are unchanged). Guests fill the frames from
  Photos or Drive/files; the event opens straight on the empty collage (no start
  screen) and the booth stays on the Review screen, sending
  collage after collage, until Quit. The Review screen gains **＋ Select** in
  every mode, to fill or replace a frame's photo; picked photos are normalised
  (EXIF rotation, 3000 px). Adds expo-image-manipulator.

- photo-booth: the Magic Mirror's camera now takes pictures from its raw (YUV)
  frames, up to 3840x2160, instead of copying the screen: a new `rawcamera`
  module (Camera2, no JPEG stream for the failing HAL to convert), tried after
  the real stills and before the screen copy; a mirror that had settled on the
  screen copy retries it. Adds a hidden `photobooth://probe` diagnostic.

- packages/photo-core: the pure TypeScript photo-studio and photo-booth share —
  frame geometry and placement (including swapping two frames' photos), frame
  detection (ported from photo-studio's former Python backend, which is removed
  with its API, its `ai_tools_shared.models.photo_studio` wire model and
  ports 7711/7811), and the photo-booth email outbox's rules.

- photo-studio: paste (Ctrl+V) or drop images into frames, a list of the last 3
  templates used (with their frames), and an Add to Clipboard button beside Export PNG.
  A recent template can be removed from the list with its ✕. Right-clicking a frame opens a menu with Paste image (and the frame's other actions).

- The repository is created. asr-svc moves here from shared-infra, with its
  evaluation tool, tests and design notes: it is a tool on top of the platform,
  not part of it. It gets its own compose project (`ai-tools`; `docker-compose.yml`
  and the dev stack's `docker-compose.dev.yml`), scripts, CI and host ports
  7700–7799 (live asr-svc 7034 becomes 7700; dev 7434 becomes 7800). Its wire
  models move from shared-infra's `shared.models.asr` to `ai_tools_shared.models.asr`,
  and shared-infra's `shared` is now a pinned git dependency. The container is
  still `asr-svc` on the `shared-infra` network, so a consumer's URL changes only
  in its port: `http://asr-svc:7700`.
