# object-detector

Label photos with bounding boxes, then train, version and tune a detector on
them. A React app (`web/`) and a Python API (`src/`) in one container, at
http://localhost:7730 — this machine only, **with no login** — and a worker on
the host (`src/ml/`) for the GPU work.

## Start

```bash
scripts/db-bootstrap.sh                  # once: the objectdetector role and databases
docker compose up -d --build object-detector   # or: uv run poe object-detector
```

Needs in `.env`: `MANAGED_SERVICES_HOST` and `POSTGRES_PASSWORD`.

You pick the photo folder in the app, which browses `/mnt` (every drive),
mounted read-only. `OBJECT_DETECTOR_IMAGES_DIR` narrows that to one folder.
`OBJECT_DETECTOR_EXCLUDED_FOLDERS` (comma separated, relative to it, default
`wsl,wslg`) names folders the app never lists, reads or serves; setting it
replaces the default.

## Use

The bar at the top leads to **Projects**, **Jobs** and **Models**. Jobs lists
every job, active ones with a progress bar; a job's page shows its progress,
what it has said so far, its settings and its result. A train or tune job
also explains each hyperparameter and lists what is fixed (the optimizer is
AdamW), and a tune job compares its trials. Models shows each
project's labelling progress and champion, and for one project trains, tunes and
promotes. Both show one project when the address says so
(`#/jobs?project=<id>`), changed or cleared with the list at the top. Jobs also
filters by type (`&kind=tune`).

**Suggest boxes** on the labelling page queues a run, and reads the photo again
when it ends. Each run goes on to photos the last one didn't reach.

Jobs run on this machine. A timer (`scripts/object-detector-ml.sh
install-timer`, run by `scripts/startup.sh`) starts the worker only when a job
is due, and it leaves when none is. A job that gets no GPU memory (the local LLM is
busy, say) goes back in the queue and tries again after
`OBJECT_DETECTOR_RETRY_SECONDS` (300).

Every suggestion shows the confidence of the model that made it. Before there
is a champion that is SAM 3's match to the class name, on a scale of its own:
compare suggestions with each other, not with a champion's. Once there is a champion,
**Suggest boxes** also gives every box its
confidence: a suggestion's own, and for yours how sure the model is of that
class in that place (0% if it sees nothing there). Under 50% is unsure:
**To review** steps through those photos, and ✓ says a box is right.
Changing a box drops its score until the next run.

It also looks for mistakes in the labels: something the champion is sure of (60%,
and its own threshold) that has no box, or is boxed as another class. **To review**
stops at these too. They are dotted on the photo and listed under its boxes: ✓ adds
the box or changes its class, ✕ says the labels are right, and it isn't raised
again. The photo stays labelled, and is trained on, either way.
The champion learnt from these same labels, so it tends to agree with them,
mistakes included, and won't find them all.

Each class button has a bar of its labelled boxes: grey below 50, then yellow
turning red as it nears 200 (rules of thumb, not limits). The Models page shows
the same per class in detail, with the jobs and whether the worker is running.

The app is dark unless you switch to light (top of each page); the browser
remembers the choice.

1. Click through the drives to a folder. A project is a folder: it gets every photo
   in it, subfolders included, and a folder has one project. Photos may be in the
   folder itself or in an `images/` inside it; both spellings are the same folder.
2. Name the classes to draw, or tick them among the labels in the files beside the
   photos (**Choose classes from the labels in this folder**), and start. **Refresh
   folder**, in the labeller, adds photos put there since and reads the label files again.
   Which photos you go through is a **mode**, switched at the top of the labeller. The
   arrows, the count and **Next unlabelled** keep to it; training and exports take the
   whole project. Switching changes nothing on the photos.

   | Mode | Photos |
   |---|---|
   | **Every photo** | all, in the folder's order |
   | **By label** | those with any label you tick, from the files beside them and from the classes boxed on them (the source *drawn here*) |
   | **Find similar** | what a search found, best match first |
   | **To review** | those with a box or a finding in doubt when you switched |
   | **Missing a label** | those with a label that had no box when you switched, confirmed or not |
3. Drag to draw a box, as many as the photo needs; the class picked at the time
   names it. Click a box to move, resize or relabel it, then `Esc` or an empty
   spot to draw again. The wheel zooms, as do the buttons at the
   bottom right, which also move and reset the view. ✨ (`e`) brightens and
   sharpens the photo on screen only; the file and training are unaffected. With ✋ on,
   choosing a box in the right panel also centres it. A selected box has
   accept, change class and delete buttons beside it. Turn on ✋ (`m`), or
   hold `Space`, and drag to
   move around the photo. Keys: `1`–`9` class, `Delete` remove, `←`/`→` (or `a`/`d`)
   previous and next.
   The list beside the photo selects a box when you click its name, and has
   buttons to change its class (✎) or delete it (🗑).
   A model's suggestion is dashed, with a `?` on its class, and stays that way
   through moving, resizing and relabelling until you accept it (✓, or
   **Accept all**). A photo with any left can't be confirmed.
   A box's edges and corners drag while it is selected. **Tighten box** (`t`)
   fits it to the thing inside, and **Tighten as I draw** does so to each new
   box: Segment Anything 2.1 tiny outlines what is in the box, without needing
   to know what it is. It runs on the CPU in the app (about a second a box); the
   image downloads the model when built (`SAM_DIR` when run outside it).
   Every change is saved as you make it, as a draft. **Confirm** (`c`) says the boxes
   are right and complete, and goes on to the next photo: only confirmed photos count
   as labelled, and are trained on and exported. Changing one makes it a draft again.
   Leaving a draft asks whether to confirm it first; you can go on without. Boxes are
   drawn with
   [Annotorious](https://annotorious.dev) on an OpenSeadragon viewer.
4. A photo with none of your classes: **No objects here**, which confirms it as it is.
5. **Export** on the home page downloads the labelled photos as a zip, in COCO
   layout (`train/`, `valid/`, `test/`, each with `_annotations.coco.json`) or
   YOLO layout (`images/`, `labels/` and `data.yaml`). Photos are upright copies
   named `<id>-<original name>`; accepted boxes only. The split is made for the
   export and may differ from a training snapshot's.
   `GET /api/projects/{id}/export` gives the COCO annotations alone, with paths
   under the images folder.

A waiting or running job has a **Stop** button. A running one's process is
interrupted, so it gives the GPU back.

**Find similar**, a mode of the labeller, searches by a label or description, by example photos, or both.
With both, choose whether a photo must match either or both; it matches one by
being among that ranking's first **Best**. Words are matched by meaning with
SigLIP 2, so photos need no labels; its probability is shown on each result, and
a slider drops word matches under it. Results can be sorted, and **Best** caps
how many are kept, examples included.

For examples, pick a few photos and the
worker ranks the folder by likeness (DINO), for you to choose from. The
examples can be narrowed by class, completed as you type: the labels in the
files beside the photos, and the classes boxed on them in any project.
An example with boxes drawn on it (of the classes named, or any) is searched for
part by part: OWLv2 proposes 50 regions in every photo, DINO compares each with
your boxed crops, scoring a photo by its closest one. Every example is also
compared as a whole photo, and the two scores, each put in terms of its own
spread, weigh equally. Each photo's embedding is
kept in the dataset, in `.embeddings/<model>/<photo name>.npz` beside it.

## Model

The **Models** page queues a project's jobs. Set up what runs them:

```bash
scripts/object-detector-ml.sh install-timer    # runs the worker while jobs are due
scripts/object-detector-litellm-key.sh         # once, only to tune with local or Modal
```

- **Suggest boxes** on untouched photos: with the champion model, or before
  there is one by searching for each class by its description (its name, unless
  you write one under **Describe the classes**), so describe what you could
  picture. **Try on 12 photos** first shows what would be found, without putting
  it on the photos: move each class's slider to the least confidence worth
  suggesting, change a description and try again, then **Save and suggest**.
  Thresholds are kept for each model separately. A champion starts from the ones
  that did best on its validation photos.
  A run takes photos nothing has searched yet first, and skips those already
  searched with the same model, descriptions and thresholds. It can keep to the
  labeller's mode. One that boxes
  nothing on 10 photos spread across the folder stops there. Suggestions show
  in the labeller to fix and accept; they never replace your work, and are not
  exported or trained on until accepted and confirmed.
- **Choose what to label next** puts the unlabelled photos in the order that should
  teach the model most: the ones the champion is least sure of first, and within
  those, the ones least like any labelled photo (DINO), so near copies come last.
  Before there is a champion only the likeness counts. **Next unlabelled** and
  **Suggest boxes** follow it; `←`/`→` keep the folder's order, and **Back to folder
  order** drops it. The photos are chosen for being hard, so scores on test photos
  labelled this way run lower than on typical ones.
- **Train** RF-DETR on a snapshot of the labelled photos (at least 3). Each run
  is logged to MLflow on pi-server and registered as a new version of
  `object-detector-project-<id>`. Its job's page compares it, class by class, with
  the champion on the same test photos, which neither was trained on: the average
  precision, and how many boxes are right and how many objects are found at the
  thresholds suggestions use. **Make champion** moves the alias; that is always
  your decision.
- **Tune**: [AIDE](https://github.com/WecoAI/aideml) tries training settings,
  asking `claude -p`, the local LLM or Modal (through shared-infra's gateway),
  then the best settings are trained and registered.

Snapshots are read-only COCO folders under `data/snapshots/`, named by the hash
of their content; a photo keeps its train/valid/test split, and photos that look
the same share one. `data/` is on this machine only and not backed up.

**Pretrained models.** Each job has an interface, an enum naming the models that can
do it, and a setting that picks one (in `.env`). To add a model: a name in the enum
(`src/models.py`), a class for it in `src/ml/vision/`, and a line in that package's
table.

| Job | Setting | Models (the first is the default) |
|---|---|---|
| Boxes for a class name | `OBJECT_DETECTOR_FINDER` | `sam3`, `owlv2` |
| Likeness of pictures | `OBJECT_DETECTOR_EMBEDDER` | `dinov3`, `dinov2` |
| Photos for words | `OBJECT_DETECTOR_MATCHER` | `siglip2` |
| Parts of a photo | `OBJECT_DETECTOR_PROPOSER` | `owlv2` |

`sam3` and `dinov3`, the defaults, need a Hugging Face account that has accepted
their licenses
([SAM 3](https://huggingface.co/facebook/sam3),
[DINOv3](https://huggingface.co/facebook/dinov3-vitb16-pretrain-lvd1689m)), signed in
here with `.venv-od-ml/bin/hf auth login` (from the repo root). Without one, set
`owlv2` and `dinov2`. How they compared is in
[docs/follow-on.md](docs/follow-on.md). Another embedder computes a folder's vectors again the
first time it is searched.

**Measure** before changing a default. This compares models on a project's own
labels, and changes nothing in it:

```bash
UV_PROJECT_ENVIRONMENT=$PWD/.venv-od-ml uv run --frozen --package object-detector --extra ml \
  object-detector-ml benchmark --project 10 --photos 160 \
  --finder owlv2 --finder sam3 --embedder dinov2 --embedder dinov3
```

It also tells whether looking harder for labelled classes helps (*Label files*).
Finders get their thresholds from half the photos and are scored on the other half.
Photos with a box that came from a suggestion are left out, since they favour the
model that made it.

**The GPU.** A job holds a lease from shared-infra's
[gpu-broker](https://github.com/bwmatson/shared-infra) while it runs
(`GPU_BROKER_API_KEY` in `.env`, the same value as shared-infra's). The broker
stops the local LLM if that is idle and in the way, and starts it again
afterwards. If it grants nothing within a minute, or can't be reached, the job
is queued again. A local tuning run gives its lease back between trials and
waits for the LLM to ask it for the next one.

**Tuning runs code a model wrote**, in a container with the GPU, no network, no
credentials, weights read-only and no test photos. The host scores the
predictions itself. `claude -p` and Modal are sent the task and the run logs, not
photos.

## Label files

They say what may be on a photo as a whole, without boxes. A label is
`category:label`, or a bare `label`, and comes from either or both of:

- **Files beside the photo:** `<base>.txt|json`, or `<base>.<source>.txt|json`, such
  as `img.original.txt`. Text is comma or newline separated. JSON is a list of
  strings, or an object with the list under `labels` or `tags`. Other layouts are
  counted as unreadable.
- **Folder names:** a folder below the project's named `category-label`, with `_` for
  spaces, gives every photo in it that label (source `folder`):
  `sea_life-great_white/img.jpg` is `sea_life:great_white`. Only names with exactly one
  `-` count, so `2024-01-05` doesn't; the project's own folder isn't read this way.

The files are never changed.

Each category is one of three, chosen when the project is made or on its **Models**
page:

| Category | What it does |
|---|---|
| **Things to box** (the usual) | its labels are clues, as below |
| **Context** (`meta` and `source` to begin with) | shown beside the photo, filterable and exported; never searched for or counted as missing a box |
| **Ignore** | left out of the panel and class choices, for a folder name that isn't a label |

COCO exports, and the COCO files beside the photos, give each image its labels under
`labels` (`[{"category": "meta", "label": "underwater"}]`); YOLO has nowhere for them.
A project made before categories were kept gets them from **Refresh folder**.

They are **clues**: a label can be wrong, and what is there can lack one. The labeller
lists them beside the photo (**Labels say**). A label means a class with the same name,
whatever its case, spaces, `-` and `_`; for others choose a new class or **same as** one,
for all photos at once. Each stays listed until it has a box or you say it is
**Not there**, and then no longer suggested. **There is also…** adds one yourself. Confirming with a label left over
asks once, and leaves the photo under **Missing a label**. **Suggest boxes** looks for
those on confirmed photos too: what it finds is listed as a disagreement, to add or
dismiss, and changes nothing by itself.

A search can also look harder for what the labels name: with
`OBJECT_DETECTOR_CLUE_SHARE` in `.env` under 1, a labelled class nothing was found for
gets its best match from that share of the usual confidence up, marked *from label*
(0.7 with a threshold of 0.5: from 0.35). Every class is still looked for as usual,
since labels can lack some. It is off (1) because it did not help when measured
([the numbers](docs/follow-on.md#look-harder-for-what-the-labels-name-by-default));
**Measure** says whether it helps on your project, and with what share, also when 30%
of the labels are left out and 20% are wrong.

## Where boxes are saved

In COCO files with the photos, YOLO files, the database, or any of them together:
ticked when a project is created (COCO and YOLO are, the database isn't) or later on
its Models page. Projects from before there was a choice are in the database only.

```
my-photos/
  a.jpg, trip/b.jpg          the photos: here, or in images/ (images/trip/b.jpg)
  labels/trip/b.txt          YOLO, a confirmed photo
  labels_draft/trip/b.txt    YOLO, a draft
  annotations/confirmed.json COCO, every confirmed photo
  annotations/draft.json     COCO, every draft
  data.yaml                  YOLO's class names
```

- A photo's draft files go when it is confirmed. Its confirmed ones stay as they were
  while you change it, until you confirm it again. No objects is an empty YOLO file, and
  a COCO image without annotations. Suggestions are never written.
- COCO's `file_name` is relative to the folder holding the photos. Entries for photos
  you didn't change are left as they are, so what another tool added stays.
- YOLO's class numbers never change once used: a class you remove keeps its line in
  `data.yaml`.
- Files the app didn't make are never replaced: a format whose files or folders are
  already there can't be ticked. Nothing is written through a link, and two photos YOLO
  would give the same file (`a.jpg`, `a.png`) get none. The labeller says why.
- The worker writes them, within a minute for the first photo and a few seconds after
  that; the app itself may only read the drives. Set up its timer (above).
- **To train YOLO elsewhere, use the export**, not this folder. A trainer looks for
  the labels of a photo kept outside `images/` beside it, where your image-level labels
  are, and takes every photo not confirmed yet as having no objects.
- Deleting the project, or unticking a format, leaves the files.

**With the database off**, a confirmed photo's boxes are only in its files: COCO's if
ticked, as it is exact, else YOLO's. They leave the database once the app has read the
file back and found the same boxes. Drafts and suggestions always stay in it, as do the
photos and how many boxes of each class they have. So:

- Moving, changing or deleting the files moves, changes or loses the labels. A file
  that is missing or can't be read is an error on its photos, never "no objects":
  they are left out of training and exports (`LEFT_OUT.txt` lists them) until it is
  put right, or you choose to label them again.
- The model's confidence in a box and your ✓ on it aren't kept, so **To review** stops
  only at findings, and **Measure** can't tell which boxes began as suggestions.

**Turning it on again** reads every confirmed photo's boxes into the database, with
what other tools changed in the files, and leaves drafts alone. It lists the photos it
couldn't read, to try again, and classes to add first. After that the database is
the main copy: changes made to the files are overwritten when they are next written.

## API

| Route | What |
|---|---|
| `GET /health` | liveness |
| `GET /api/folders`, `/api/folders/labels` | browse the images folder, count its labels |
| `PUT /api/projects/{id}/mode`; `GET .../labels`; `GET .../images/{position}/around` | which photos to work through, the labels to pick them by, and a photo's place among them |
| `POST /api/projects/{id}/refresh` | add the folder's new photos and read its label files again |
| `GET`, `POST /api/projects`; `GET`, `DELETE /api/projects/{id}`; `PUT .../classes` | projects |
| `GET`, `PUT /api/projects/{id}/images/{position}`; `GET .../file` | one photo and its boxes; `done` confirms them |
| `POST /api/projects/{id}/sync`; `POST .../images/{position}/again` | read the files' boxes into the database again; give up on boxes that can't be read |
| `PUT /api/projects/{id}/save-to`; `GET /api/folders/place` | where boxes are kept; where a folder's files would go, and what is in the way |
| `GET`, `PUT /api/files/behind` | what the worker is to write, and how it went |
| `PUT /api/projects/{id}/categories` | what each category of label does |
| `PUT /api/projects/{id}/hints` | how to look for each class: a description, thresholds by model, and other names in labels |
| `PUT /api/projects/{id}/images/{position}/clues`; `GET /api/projects/{id}/missing` | what a person says is or isn't on a photo; how many photos have a label without a box |
| `GET /api/projects/{id}/next-unlabelled` | navigation |
| `GET /api/projects/{id}/next-unsure` | next photo with a box or a finding to review |
| `PUT /api/projects/{id}/priorities` | the order to label photos in, by position |
| `PUT /api/projects/{id}/images/{position}/findings`, `POST .../findings/{id}/dismissed` | what the champion is sure of that isn't labelled; a person's ✕ |
| `PUT /api/projects/{id}/images/{position}/scores`, `POST .../reviewed` | the worker's confidence; a person's ✓ |
| `GET /api/jobs/due` | how much the worker has to do: jobs that may run now, and files to write |
| `GET /api/worker` | whether a worker is there to run jobs |
| `POST /api/projects/{id}/images/{position}/tighten` | the given box fitted to what is in it |
| `GET /api/projects/{id}/dataset?format=coco\|yolo`, `/export` | dataset zip, COCO annotations |

There is no login, so it is published on loopback only, answers only to the
`localhost` host names, and takes writes only as JSON, which keeps other web
pages in your browser from reaching it. Any program on this machine can.

## Data

Projects, boxes and jobs are in Postgres on pi-server, database `objectdetector`
(in the platform's daily backup). The app reaches it through async SQLAlchemy
repositories (`src/db/`) and brings it up to date at startup with Alembic
(`src/migrations/`). Photos stay where they are: nothing is uploaded, copied
elsewhere or changed (a training snapshot holds copies under `data/`).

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

Ideas for later, and what would make each worth doing: [docs/follow-on.md](docs/follow-on.md).
