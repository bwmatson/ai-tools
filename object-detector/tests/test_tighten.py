from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from src.models import Box
from src.tighten import Tightener, box_of

DRAWN = Box(class_name="cat", x=10, y=10, width=50, height=20)


def test_the_box_goes_around_the_outline() -> None:
    mask = np.zeros((200, 200), bool)  # two mask pixels to each image pixel
    mask[30:50, 40:100] = True

    found = box_of(mask, DRAWN, 100, 100)

    assert (found.x, found.y, found.width, found.height) == (20, 15, 30, 10)
    assert found.class_name == "cat"


def test_an_outline_far_outside_or_missing_leaves_the_box_as_drawn() -> None:
    mask = np.zeros((100, 100), bool)
    mask[80:90, 80:90] = True

    assert box_of(mask, DRAWN, 100, 100) == DRAWN


def test_without_the_model_the_app_says_so(client: TestClient, tmp_path: Path) -> None:
    assert not Tightener(tmp_path).available
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()

    response = client.post(f"/api/projects/{made['id']}/images/0/tighten", json=DRAWN.model_dump())

    assert response.status_code == 503
