"""The worker's view of the web app's API."""

import httpx

from src.models import (
    Box,
    FileReport,
    FileWork,
    Finding,
    ImageRecord,
    Job,
    JobUpdate,
    Project,
)


class Api:
    def __init__(self, url: str, client: httpx.Client | None = None) -> None:
        self._http = client or httpx.Client(base_url=url, timeout=120)

    def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        response = self._http.request(method, url, **kwargs)
        response.raise_for_status()
        return response

    def project(self, project_id: int) -> Project:
        return Project.model_validate(self._send("GET", f"/api/projects/{project_id}").json())

    def images(self, project_id: int) -> list[ImageRecord]:
        rows = self._send("GET", f"/api/projects/{project_id}/images").json()
        return [ImageRecord.model_validate(row) for row in rows]

    def suggest(self, project_id: int, position: int, boxes: list[Box], by: str) -> bool:
        """False when a person has labelled the image meanwhile."""
        response = self._http.put(
            f"/api/projects/{project_id}/images/{position}/suggestions",
            json={"boxes": [box.model_dump() for box in boxes], "by": by},
        )
        if response.status_code == 409:
            return False
        response.raise_for_status()
        return True

    def score(self, project_id: int, position: int, boxes: list[Box]) -> None:
        self._send(
            "PUT",
            f"/api/projects/{project_id}/images/{position}/scores",
            json={"boxes": [box.model_dump() for box in boxes]},
        )

    def find(self, project_id: int, position: int, findings: list[Finding], by: str = "") -> None:
        self._send(
            "PUT",
            f"/api/projects/{project_id}/images/{position}/findings",
            json={"findings": [f.model_dump(mode="json") for f in findings], "by": by},
        )

    def prioritise(self, project_id: int, positions: list[int]) -> None:
        url = f"/api/projects/{project_id}/priorities"
        self._send("PUT", url, json={"positions": positions})

    def files_behind(self) -> list[FileWork]:
        return [FileWork.model_validate(w) for w in self._send("GET", "/api/files/behind").json()]

    def files_written(self, reports: list[FileReport]) -> None:
        rows = [report.model_dump() for report in reports]
        self._send("PUT", "/api/files/behind", json=rows)

    def claim(self) -> Job | None:
        found = self._send("POST", "/api/jobs/claim", json={}).json()
        return Job.model_validate(found) if found else None

    def job(self, job_id: int) -> Job:
        return Job.model_validate(self._send("GET", f"/api/jobs/{job_id}").json())

    def jobs(self) -> list[Job]:
        return [Job.model_validate(row) for row in self._send("GET", "/api/jobs").json()]

    def update_job(self, job_id: int, update: JobUpdate) -> None:
        self._send("PUT", f"/api/jobs/{job_id}", json=update.model_dump(exclude_none=True))
