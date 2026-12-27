# object-detector

Tooling to label still photos and, in later steps, train, version and tune an
object detector. So far it is the labelling app: [Label Studio](https://labelstud.io),
at http://localhost:7730 (this machine only).

## Start

```bash
scripts/db-bootstrap.sh              # once: the labelstudio role and databases
docker compose up -d label-studio
```

Needs `MANAGED_SERVICES_HOST` and `POSTGRES_PASSWORD` in `.env`. The first
visit creates your account.

## Label and export

1. Create a project and choose the **Object Detection with Bounding Boxes**
   template; enter your class names.
2. Add photos: upload them in the browser, or set `OBJECT_DETECTOR_IMAGES_DIR`
   in `.env` to a folder, restart, and add it as *Local files* storage under
   `/images` in the project's Cloud Storage settings.
3. Draw the boxes.
4. **Export** → COCO.

## Where things are kept

| What | Where |
|---|---|
| Projects, labels, accounts | Postgres on pi-server, database `labelstudio` (in the platform's daily backup) |
| Uploaded photos, Label Studio's secret key | the Docker volume `ai-tools_label-studio-data` — **not backed up** |
| Your photo folder | `OBJECT_DETECTOR_IMAGES_DIR`, mounted read-only |

`docker compose down --volumes` deletes the uploaded photos. Keep originals
elsewhere.
