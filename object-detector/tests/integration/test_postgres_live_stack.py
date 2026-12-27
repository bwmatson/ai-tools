"""PostgresStore against a real server: set OBJECT_DETECTOR_TEST_DSN to run it."""

import os

import pytest
from psycopg.conninfo import conninfo_to_dict
from src.models import Box
from src.postgres import PostgresStore

pytestmark = pytest.mark.integration


def test_a_project_round_trips() -> None:
    dsn = os.environ.get("OBJECT_DETECTOR_TEST_DSN")
    if not dsn:
        pytest.skip("OBJECT_DETECTOR_TEST_DSN is not set")
    store = PostgresStore(**conninfo_to_dict(dsn))
    store.migrate()
    store.migrate()

    project = store.create_project("t", "f", ["cat"], ["f/a.jpg", "f/b.jpg"])
    image = store.get_image(project.id, 0)
    store.set_image_size(image.id, 100, 50)
    store.save(image.id, [Box(class_name="cat", x=1, y=2, width=3, height=4)], True)

    assert store.get_project(project.id).done == 1
    assert store.classes_in_use(project.id) == {"cat"}
    assert store.next_unlabelled(project.id, 1) == 1
    assert store.done_images(project.id)[0].boxes[0].height == 4
    store.delete_project(project.id)
    assert store.get_image(project.id, 0) is None
