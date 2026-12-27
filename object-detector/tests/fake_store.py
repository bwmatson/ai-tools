from datetime import UTC, datetime

from src.models import Box, ImageRecord, Job, JobStatus, Project


class MemoryStore:
    def __init__(self) -> None:
        self.projects: dict[int, Project] = {}
        self.images: dict[int, list[ImageRecord]] = {}
        self.jobs: dict[int, Job] = {}

    def _counted(self, project: Project) -> Project:
        done = sum(i.done for i in self.images[project.id])
        return project.model_copy(update={"done": done})

    def list_projects(self):
        return [self._counted(p) for p in self.projects.values()]

    def get_project(self, project_id):
        found = self.projects.get(project_id)
        return self._counted(found) if found else None

    def create_project(self, name, folder, classes, paths):
        number = len(self.projects) + 1
        self.images[number] = [
            ImageRecord(id=number * 1000 + i, position=i, path=p) for i, p in enumerate(paths)
        ]
        self.projects[number] = Project(
            id=number, name=name, folder=folder, classes=classes, images=len(paths), done=0
        )
        return self.projects[number]

    def delete_project(self, project_id):
        del self.projects[project_id], self.images[project_id]

    def set_classes(self, project_id, classes):
        self.projects[project_id].classes = classes

    def classes_in_use(self, project_id):
        return {b.class_name for i in self.images[project_id] for b in i.boxes}

    def get_image(self, project_id, position):
        images = self.images.get(project_id, [])
        return images[position].model_copy() if 0 <= position < len(images) else None

    def _find(self, image_id):
        return next(i for images in self.images.values() for i in images if i.id == image_id)

    def set_image_size(self, image_id, width, height):
        image = self._find(image_id)
        image.width, image.height = width, height

    def save(self, image_id, boxes: list[Box], done):
        image = self._find(image_id)
        image.boxes, image.done = boxes, done

    def next_unlabelled(self, project_id, after):
        open_ = [i.position for i in self.images[project_id] if not i.done]
        return next((p for p in open_ if p > after), open_[0] if open_ else None)

    def done_images(self, project_id):
        return [i for i in self.images[project_id] if i.done]

    def all_images(self, project_id):
        return [i.model_copy() for i in self.images[project_id]]

    def create_job(self, kind, params):
        number = len(self.jobs) + 1
        self.jobs[number] = Job(
            id=number,
            kind=kind,
            params=params,
            status=JobStatus.QUEUED,
            created_at=datetime.now(UTC),
        )
        return self.jobs[number]

    def get_job(self, job_id):
        return self.jobs.get(job_id)

    def list_jobs(self, limit=50):
        return list(reversed(self.jobs.values()))[:limit]

    def claim_job(self):
        for job in self.jobs.values():
            if job.status == JobStatus.QUEUED:
                job.status = JobStatus.RUNNING
                return job
        return None

    def update_job(self, job_id, update):
        for name, value in update.model_dump(exclude_none=True).items():
            setattr(self.jobs[job_id], name, value)
