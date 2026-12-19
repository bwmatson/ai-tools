"""/health and /v1/models (asr-streaming-service change, task 1.3).

The app factory takes the load step as a callable; its lifespan runs it in the
background and sets `app.state.ready` (an asyncio.Event) when it returns, so a
request can be made while loading. Starlette's TestClient drives it over the
ASGI interface with the real lifespan.
"""

import asyncio
import logging

import pytest
import shared.auth
from ai_tools_shared.models.asr import ModelInfo, ModelList
from fastapi.testclient import TestClient
from src.main import create_app


async def _no_load() -> None:
    return None


def _models(client: TestClient, headers: dict[str, str]):
    return client.get("/v1/models", headers=headers)


def test_health_is_open_and_not_ready_until_the_load_step_completes(settings):
    gate = asyncio.Event()

    async def load() -> None:
        await gate.wait()

    app = create_app(settings, load_models=load)
    with TestClient(app) as client:
        loading = client.get("/health")
        assert loading.status_code == 503
        assert loading.json()["ready"] is False

        client.portal.call(gate.set)
        client.portal.call(app.state.ready.wait)

        ready = client.get("/health")
        assert ready.status_code == 200
        assert ready.json()["ready"] is True


@pytest.mark.parametrize("headers", [{}, {"X-Api-Key": "wrong"}], ids=["missing", "wrong"])
def test_models_refuses_a_missing_or_wrong_key(settings, api_key, headers):
    with TestClient(create_app(settings, load_models=_no_load)) as client:
        assert _models(client, headers).status_code == 401


def test_models_lists_the_two_configured_models_and_revisions(
    settings, api_key, asr_revision, diarizer_revision
):
    with TestClient(create_app(settings, load_models=_no_load)) as client:
        response = _models(client, {"X-Api-Key": api_key})

    assert response.status_code == 200
    assert ModelList.model_validate(response.json()) == ModelList(
        data=[
            ModelInfo(id=settings.asr_model_id, revision=asr_revision),
            ModelInfo(id=settings.asr_diarizer_model_id, revision=diarizer_revision),
        ]
    )


def test_the_key_is_checked_through_shared_auth(settings, monkeypatch):
    seen: list[str] = []

    def accepting(headers, **_kwargs) -> bool:
        seen.append(headers.get("X-Api-Key", ""))
        return True

    monkeypatch.setattr(shared.auth, "check_api_key", accepting)

    with TestClient(create_app(settings, load_models=_no_load)) as client:
        response = _models(client, {"X-Api-Key": "anything"})

    assert response.status_code == 200
    assert seen == ["anything"]


def test_a_failed_load_step_is_logged_and_the_service_stays_not_ready(settings, caplog):
    async def failing_load() -> None:
        raise RuntimeError("cuda out of memory")

    app = create_app(settings, load_models=failing_load)
    with caplog.at_level(logging.ERROR), TestClient(app) as client:
        client.portal.call(app.state.load_task_done.wait)

        health = client.get("/health")

    assert health.status_code == 503
    assert any(r.exc_info and "cuda out of memory" in str(r.exc_info[1]) for r in caplog.records)
