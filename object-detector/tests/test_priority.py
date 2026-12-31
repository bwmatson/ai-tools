import numpy as np
from fastapi.testclient import TestClient
from src.ml import jobs
from src.ml.priority import doubt, farthest_first, order
from src.models import Box, ImageRecord


def at(degrees: float) -> np.ndarray:
    turned = np.radians(degrees)
    return np.array([np.cos(turned), np.sin(turned)], dtype=np.float32)


def test_the_least_familiar_photo_is_first_and_copies_are_last() -> None:
    photos = {"like it": at(5), "far": at(90), "copy of far": at(91), "between": at(45)}

    ordered = order(photos, [at(0)], None)

    assert ordered[0] in ("far", "copy of far")
    assert ordered[1] == "between"
    assert set(ordered) == set(photos)


def test_with_nothing_labelled_an_ordinary_photo_is_first() -> None:
    photos = np.array([at(0), at(10), at(20), at(90)])

    ordered = farthest_first(photos, np.array([]))

    assert ordered[:2] == [2, 3]
    assert sorted(ordered) == [0, 1, 2, 3]


def test_only_so_many_are_picked_one_by_one(monkeypatch) -> None:
    monkeypatch.setattr("src.ml.priority.PICKED", 2)
    photos = np.array([at(d) for d in (10, 90, 50, 30)])

    ordered = farthest_first(photos, np.array([at(0)]))

    assert ordered[0] == 1
    assert sorted(ordered) == [0, 1, 2, 3]


def test_the_photos_a_champion_is_least_sure_of_come_first() -> None:
    photos = {str(n): at(n) for n in range(6)}
    doubts = {"0": 0.9, "1": 0.8, "2": 0.5, "3": 0.4, "4": 0.1}

    ordered = order(photos, [at(0)], doubts)

    assert [set(ordered[i : i + 2]) for i in (0, 2, 4)] == [{"0", "1"}, {"2", "3"}, {"4", "5"}]


def test_a_close_call_is_a_doubt_and_an_empty_photo_is_not() -> None:
    box = Box(class_name="cat", x=0, y=0, width=9, height=9)
    limits = {"cat": 0.6}

    assert doubt([(box, 0.6), (box, 0.99)], limits) == 1
    assert 0 < doubt([(box, 0.99)], limits) < 0.5
    assert doubt([], limits) == 0
    assert doubt([(box, 0.5)], {"dog": 0.6}) == 0


def test_suggestions_are_made_in_that_order_too() -> None:
    images = [
        ImageRecord(id=n, position=n, path=f"{n}", priority=priority, suggested_by=by)
        for n, (priority, by) in enumerate([(2, None), (None, None), (0, "old"), (1, None)])
    ]

    assert [i.position for i in jobs.to_search(images, lambda _: "new")] == [3, 0, 1, 2]


def test_next_unlabelled_follows_the_order_and_wraps(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    url = f"/api/projects/{made['id']}"

    def after(position: int) -> int | None:
        return client.get(f"{url}/next-unlabelled?after={position}").json()["position"]

    assert [after(-1), after(0), after(1), after(2)] == [0, 1, 2, 0]
    ordered = client.put(f"{url}/priorities", json={"positions": [2, 0, 1, 99]}).json()
    assert ordered["prioritised"] == 3
    assert [after(-1), after(2), after(0), after(1)] == [2, 0, 1, 2]

    client.put(f"{url}/images/0", json={"boxes": [], "done": True})
    assert (after(2), after(0)) == (1, 1)
    assert client.get(url).json()["prioritised"] == 2

    assert client.put(f"{url}/priorities", json={"positions": []}).json()["prioritised"] == 0
    assert after(-1) == 1
