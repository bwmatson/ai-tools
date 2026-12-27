# object-detector

Label photos with bounding boxes, then train, version and tune a detector on
them. A React app (`web/`) and a Python API (`src/`) in one container, at
http://localhost:7730 — this machine only, **with no login** — and a worker on
the host (`src/ml/`) for the GPU work.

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
5. **Export** on the home page downloads the labelled photos as a zip, in COCO
   layout (`train/`, `valid/`, `test/`, each with `_annotations.coco.json`) or
   YOLO layout (`images/`, `labels/` and `data.yaml`). Photos are upright copies
   named `<id>-<original name>`; accepted boxes only. The split is made for the
   export and may differ from a training snapshot's.
   `GET /api/projects/{id}/export` gives the COCO annotations alone, with paths
   under the images folder.

Also on the home page, **Find similar**: pick a few example photos and the
worker ranks the folder by likeness (DINOv2), for you to choose from.

## Model

The **Model** page of a project queues jobs; start the worker first:

```bash
scripts/object-detector-ml.sh start            # status | stop
scripts/object-detector-litellm-key.sh         # once, only to tune with local or Modal
```

- **Suggest boxes** on untouched photos: with the champion model, or before
  there is one by looking for things like your boxes (OWLv2). Suggestions show
  in the labeller to fix and accept; they never replace your work, and are not
  exported or trained on until accepted.
- **Train** RF-DETR on a snapshot of the labelled photos (at least 3). Each run
  is logged to MLflow on pi-server and registered as a new version of
  `object-detector-project-<id>`. **Make champion** moves the alias.
- **Tune**: [AIDE](https://github.com/WecoAI/aideml) tries training settings,
  asking `claude -p`, the local LLM or Modal (through shared-infra's gateway),
  then the best settings are trained and registered.

Snapshots are read-only COCO folders under `data/snapshots/`, named by the hash
of their content; a photo keeps its train/valid/test split, and photos that look
the same share one. `data/` is on this machine only and not backed up.

**The GPU.** If there is not enough free memory, the worker waits until the local
LLM has had no request for 5 minutes, stops it, and starts it again afterwards.
If it is in use, or can't be asked, the job fails and nothing is stopped. A local
tuning run starts it again between trials to ask it for the next one. If a run
was killed: `scripts/object-detector-ml.sh release` (the worker also does this
when it starts).

**Tuning runs code a model wrote**, in a container with the GPU, no network, no
credentials, weights read-only and no test photos. The host scores the
predictions itself. `claude -p` and Modal are sent the task and the run logs, not
photos.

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
| `GET /api/projects/{id}/next-unlabelled` | navigation |
| `GET /api/projects/{id}/dataset?format=coco\|yolo`, `/export` | dataset zip, COCO annotations |

There is no login, so it is published on loopback only, answers only to the
`localhost` host names, and takes writes only as JSON, which keeps other web
pages in your browser from reaching it. Any program on this machine can.

## Data

Projects, boxes and jobs are in Postgres on pi-server, database `objectdetector`
(in the platform's daily backup). The app reaches it through async SQLAlchemy
repositories (`src/db/`) and brings it up to date at startup with Alembic
(`src/migrations/`). Photos stay where they are: nothing is uploaded, copied
elsewhere or changed (a training snapshot holds copies under `data/`). A project
lists the files it found when it was made; files added later aren't in it.

After changing `src/db/tables.py`, add a revision from `object-detector/`, with
the database settings in the environment:

```bash
uv run --package object-detector alembic revision --autogenerate -m "..."
```

## Develop

`npm run dev --workspace=object-detector-web` serves the app on 7731, proxying
the API to 7730. The unit tests run the repositories and migrations on SQLite;
`OBJECT_DETECTOR_TEST_URL` (`postgresql+psycopg://…`, never the live database)
runs the Postgres test (`pytest -m integration`). The `ml` tests that need the
extra: `uv run --package object-detector --extra ml --with pytest pytest object-detector`.
