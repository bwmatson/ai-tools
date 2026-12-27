# object-detector

Label photos with bounding boxes. Training, versioning and tuning the detector
come later. A React app (`web/`) and a Python API (`src/`) in one container, at
http://localhost:7730 — this machine only, **with no login**.

## Start

```bash
scripts/db-bootstrap.sh                  # once: the objectdetector role and databases
docker compose up -d --build object-detector
```

Needs in `.env`: `MANAGED_SERVICES_HOST` and `POSTGRES_PASSWORD`.

You pick the photo folder in the app, which browses `/mnt` (every drive),
mounted read-only. `OBJECT_DETECTOR_IMAGES_DIR` narrows that to one folder.
`OBJECT_DETECTOR_EXCLUDED_FOLDERS` (comma separated, relative to it, default
`wsl,wslg`) names folders the app never lists, reads or serves; setting it
replaces the default.

## Use

1. Click through the drives to a folder, then **every image** (subfolders
   included) or **pick by label** (**Read the labels** to list them;
   the result is reused for 5 minutes).
2. Name the classes to draw and start.
3. Drag to draw a box; click a box to move or resize it. The wheel zooms; `h`
   switches between drawing and moving the image. Keys:
   `1`–`9` class, `Delete` remove, `←`/`→` (or `a`/`d`) previous and next.
   Every change is saved as you make it. Boxes are drawn with
   [Annotorious](https://annotorious.dev) on an OpenSeadragon viewer.
4. A photo with none of your classes: **No objects here**, so it counts as
   labelled.
5. **Export COCO** on the home page: labelled photos only, `file_name` relative
   to `/mnt` (or `OBJECT_DETECTOR_IMAGES_DIR`).

Not yet here: find similar photos, and boxes suggested by a model.

## Label files

Pick by label reads files beside each image: `<base>.txt|json`, or
`<base>.<source>.txt|json`. Text is comma or newline separated, each label with
an optional `category:` prefix. JSON is a list of strings, or an object with the
list under `labels` or `tags`. Other layouts are counted as unreadable. They only
choose photos; they don't create boxes.

## API

| Route | What |
|---|---|
| `GET /health` | liveness |
| `GET /api/folders`, `/api/folders/labels` | browse the images folder, count its labels |
| `GET`, `POST /api/projects`; `GET`, `DELETE /api/projects/{id}`; `PUT .../classes` | projects |
| `GET`, `PUT /api/projects/{id}/images/{position}`; `GET .../file` | one photo and its boxes |
| `GET /api/projects/{id}/next-unlabelled`, `/export` | navigation, COCO |

There is no login, so it is published on loopback only, answers only to the
`localhost` host names, and takes writes only as JSON, which keeps other web
pages in your browser from reaching it. Any program on this machine can.

## Data

Projects and boxes are in Postgres on pi-server, database `objectdetector` (in
the platform's daily backup). Photos stay where they are: nothing is uploaded,
copied or changed. A project lists the files it found when it was made; files
added later aren't in it.

## Develop

`npm run dev --workspace=object-detector-web` serves the app on 7731, proxying
the API to 7730. `OBJECT_DETECTOR_TEST_DSN` runs the Postgres test
(`pytest -m integration`).
