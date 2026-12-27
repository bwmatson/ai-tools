"""The Store on Postgres. One connection per call: a single user, on the LAN."""

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.models import Box, ImageRecord, Job, JobKind, JobUpdate, Project

SCHEMA = """
create table if not exists projects (
    id bigint generated always as identity primary key,
    name text not null,
    folder text not null,
    classes text[] not null,
    created_at timestamptz not null default now()
);
create table if not exists images (
    id bigint generated always as identity primary key,
    project_id bigint not null references projects on delete cascade,
    position integer not null,
    path text not null,
    width integer,
    height integer,
    done boolean not null default false,
    unique (project_id, position)
);
create table if not exists boxes (
    id bigint generated always as identity primary key,
    image_id bigint not null references images on delete cascade,
    class_name text not null,
    x double precision not null,
    y double precision not null,
    width double precision not null,
    height double precision not null
);
create index if not exists boxes_image on boxes (image_id);
alter table boxes add column if not exists suggested boolean not null default false;
create table if not exists jobs (
    id bigint generated always as identity primary key,
    kind text not null,
    params jsonb not null,
    status text not null default 'queued',
    message text not null default '',
    result jsonb,
    created_at timestamptz not null default now()
);
"""

PROJECTS = """
select p.id, p.name, p.folder, p.classes,
       count(i.id) as images, count(i.id) filter (where i.done) as done
from projects p left join images i on i.project_id = p.id
{where}
group by p.id order by p.created_at desc, p.id desc
"""

IMAGE = "select id, position, path, width, height, done from images"
BOX = "select image_id, class_name, x, y, width, height, suggested from boxes"
JOB = "id, kind, params, status, message, result, created_at"


class PostgresStore:
    def __init__(self, **connection: object) -> None:
        self._connection = connection

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(**self._connection, row_factory=dict_row, connect_timeout=10)

    def migrate(self) -> None:
        with self._connect() as db:
            db.execute(SCHEMA)

    def list_projects(self) -> list[Project]:
        with self._connect() as db:
            return [Project(**row) for row in db.execute(PROJECTS.format(where=""))]

    def get_project(self, project_id: int) -> Project | None:
        with self._connect() as db:
            query = PROJECTS.format(where="where p.id = %s")
            row = db.execute(query, (project_id,)).fetchone()
        return Project(**row) if row else None

    def create_project(
        self, name: str, folder: str, classes: list[str], paths: list[str]
    ) -> Project:
        with self._connect() as db:
            row = db.execute(
                "insert into projects (name, folder, classes) values (%s, %s, %s) returning id",
                (name, folder, classes),
            ).fetchone()
            with db.cursor().copy("copy images (project_id, position, path) from stdin") as copy:
                for position, path in enumerate(paths):
                    copy.write_row((row["id"], position, path))
        return Project(
            id=row["id"], name=name, folder=folder, classes=classes, images=len(paths), done=0
        )

    def delete_project(self, project_id: int) -> None:
        with self._connect() as db:
            db.execute("delete from projects where id = %s", (project_id,))

    def set_classes(self, project_id: int, classes: list[str]) -> None:
        with self._connect() as db:
            db.execute("update projects set classes = %s where id = %s", (classes, project_id))

    def classes_in_use(self, project_id: int) -> set[str]:
        with self._connect() as db:
            rows = db.execute(
                "select distinct b.class_name from boxes b join images i on i.id = b.image_id "
                "where i.project_id = %s",
                (project_id,),
            )
            return {row["class_name"] for row in rows}

    def get_image(self, project_id: int, position: int) -> ImageRecord | None:
        with self._connect() as db:
            row = db.execute(
                f"{IMAGE} where project_id = %s and position = %s", (project_id, position)
            ).fetchone()
            if not row:
                return None
            boxes = db.execute(f"{BOX} where image_id = %s order by id", (row["id"],)).fetchall()
        return ImageRecord(**row, boxes=[Box.model_validate(b) for b in boxes])

    def set_image_size(self, image_id: int, width: int, height: int) -> None:
        with self._connect() as db:
            db.execute(
                "update images set width = %s, height = %s where id = %s",
                (width, height, image_id),
            )

    def save(self, image_id: int, boxes: list[Box], done: bool) -> None:
        with self._connect() as db:
            db.execute("update images set done = %s where id = %s", (done, image_id))
            db.execute("delete from boxes where image_id = %s", (image_id,))
            db.cursor().executemany(
                "insert into boxes (image_id, class_name, x, y, width, height, suggested) "
                "values (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (image_id, b.class_name, b.x, b.y, b.width, b.height, b.suggested)
                    for b in boxes
                ],
            )

    def next_unlabelled(self, project_id: int, after: int) -> int | None:
        with self._connect() as db:
            row = db.execute(
                "select position from images where project_id = %s and not done "
                "order by position <= %s, position limit 1",
                (project_id, after),
            ).fetchone()
        return row["position"] if row else None

    def done_images(self, project_id: int) -> list[ImageRecord]:
        return [image for image in self.all_images(project_id) if image.done]

    def all_images(self, project_id: int) -> list[ImageRecord]:
        with self._connect() as db:
            images = db.execute(
                f"{IMAGE} where project_id = %s order by position", (project_id,)
            ).fetchall()
            boxes: dict[int, list[Box]] = {}
            for row in db.execute(
                f"{BOX} where image_id in (select id from images where project_id = %s) order by id",
                (project_id,),
            ):
                boxes.setdefault(row["image_id"], []).append(Box.model_validate(row))
        return [ImageRecord(**row, boxes=boxes.get(row["id"], [])) for row in images]

    def create_job(self, kind: JobKind, params: dict) -> Job:
        with self._connect() as db:
            row = db.execute(
                f"insert into jobs (kind, params) values (%s, %s) returning {JOB}",
                (kind, Jsonb(params)),
            ).fetchone()
        return Job(**row)

    def get_job(self, job_id: int) -> Job | None:
        with self._connect() as db:
            row = db.execute(f"select {JOB} from jobs where id = %s", (job_id,)).fetchone()
        return Job(**row) if row else None

    def list_jobs(self, limit: int = 50) -> list[Job]:
        with self._connect() as db:
            rows = db.execute(f"select {JOB} from jobs order by id desc limit %s", (limit,))
            return [Job(**row) for row in rows]

    def claim_job(self) -> Job | None:
        with self._connect() as db:
            row = db.execute(
                "update jobs set status = 'running' where id = (select id from jobs "
                "where status = 'queued' order by id limit 1 for update skip locked) "
                f"returning {JOB}"
            ).fetchone()
        return Job(**row) if row else None

    def update_job(self, job_id: int, update: JobUpdate) -> None:
        changes = update.model_dump(exclude_none=True)
        if not changes:
            return
        if "result" in changes:
            changes["result"] = Jsonb(changes["result"])
        # Column names come from JobUpdate's fields, never from the request.
        columns = ", ".join(f"{name} = %s" for name in changes)
        with self._connect() as db:
            db.execute(f"update jobs set {columns} where id = %s", (*changes.values(), job_id))
