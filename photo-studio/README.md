# photo-studio

Fill a design template with photos. Upload a template (a PNG whose transparent
windows are the photo spots works best), drag photos onto the frames, zoom with
the wheel or slider, drag to reposition. A photo always covers its frame and can
never be dragged or zoomed past it. Export the result as a PNG, or copy it to the
clipboard (the browser allows that only on https or localhost).

Based on the design in [../designs/Main.dc.html](../designs/Main.dc.html).

| Part | What | Port |
|---|---|---|
| [web/](web/) | React 19 + TypeScript + Vite + Tailwind 4 app, served as static files by nginx | 7710 (dev 7810) |

There is no backend: templates and photos never leave the browser. The pure
logic — placement rules and frame detection — lives in
[../packages/photo-core](../packages/photo-core/), shared with photo-booth.
No authentication: a local tool, not for exposure beyond the LAN.

## Installable (PWA)

The app is a progressive web app: a manifest plus a service worker
(vite-plugin-pwa, Workbox `generateSW`) that precaches the whole build, so it
installs to the home screen or desktop and runs offline. A new build is
fetched in the background and takes over on the next launch. Browsers install
and run service workers only on https or `localhost`, so over plain
`http://<lan-ip>:7710` it stays an ordinary web page. nginx serves `sw.js` and
the manifest with `Cache-Control: no-cache`. The icons are rendered from
`web/public/icon.svg` by `npm run generate-icons` (in `web/`) and committed.

## How frames are found

`src/detectTemplate.ts` draws the template on an `OffscreenCanvas` at 480 px on
its long side and hands the pixels to photo-core's `detectFrames`. Connected
transparent areas (alpha < 128) become frames. With none, plain white areas
(opaque, every channel above 240) that do not touch the template's edge do, so a
white page around a design is not a frame. Areas under 0.4% of the template are
ignored. Each frame is its area's bounding box, in reading order. When detection
finds nothing, the user draws the frames (**Draw frame**).

## Core logic (web)

- photo-core's `geometry.ts` and `placement.ts` — the placement rules, pure and
  unit-tested: a photo's `zoom` (1–8, 1 = just covers the frame) and offset are
  clamped so it always covers its frame; zooming keeps the point under the
  cursor fixed.
- `src/studio.ts` — the app state as a reducer (frames, photos, selection),
  calling photo-core's frame operations.
- `src/components/` — sidebar (template / frames / photos), the stage with a
  `FrameView` per frame (pointer drag, wheel and keyboard zoom, drop targets),
  and the inspector.
- `src/recent.ts` — the last 3 templates used, kept in the browser's IndexedDB
  (the image, plus the frames it had when last used, so reopening is instant).
  Each thumbnail has a ✕ to remove it (it appears on hover or keyboard focus,
  always on touch screens). Removing the template that is open leaves it on the
  stage but stops tracking it. The list is per browser.
- Images come in by file picker, drag and drop (onto a frame, the stage or the
  tray) or paste: Ctrl+V (into the selected frame, else the empty ones), or
  right-click a frame → **Paste image** (reads the clipboard on demand; needs
  https or localhost and the browser's permission, otherwise it points to Ctrl+V).
  The same menu has Choose/Replace file, Fit, Remove photo and Delete frame. An
  image dragged from another web page is fetched by URL, which that site's CORS
  rules may refuse.
- `src/exportPng.ts` — renders at the template's own resolution (capped at 6000
  px), in the browser.
- Layering: the template is drawn over the photos (they show through its
  windows), or under them, clipped to each frame — **Template on top** toggles.

## Develop

From the repo root:

```bash
npm install
uv run poe photo-studio                     # http://localhost:7710
npm test --workspace=photo-studio-web       # vitest
npm test --workspace=photo-core             # the shared logic's tests
```
