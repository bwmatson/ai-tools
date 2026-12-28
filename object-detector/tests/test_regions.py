from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from src import folders
from src.ml.regions import CACHE_AS, distinct, mixed, rank_regions
from src.ml.similar import Cache


def colour(image: Image.Image) -> list[float]:
    red, _, blue = image.getpixel((image.width // 2, image.height // 2))
    return [red / 255, blue / 255]


def test_a_photo_is_found_by_a_part_of_it(tmp_path: Path) -> None:
    (tmp_path / "pets").mkdir()
    plain = Image.new("RGB", (100, 100), "blue")
    part = plain.copy()
    part.paste(Image.new("RGB", (20, 20), "red"), (70, 70))
    example = Image.new("RGB", (100, 100), "red")
    for name, image in [("example.png", example), ("has.png", part), ("not.png", plain)]:
        image.save(tmp_path / "pets" / name)
    root = folders.Root(path=tmp_path, excluded=())
    proposed: list[int] = []

    def propose(image: Image.Image) -> list[tuple[float, float, float, float]]:
        proposed.append(1)
        return [(0, 0, 40, 40), (70, 70, 90, 90)]

    def search() -> list[dict]:
        return rank_regions(
            root,
            "pets",
            {"pets/example.png": [(10, 10, 50, 50)]},
            10,
            Cache(root, CACHE_AS),
            propose,
            lambda images: [colour(i) for i in images],
        )

    found = search()
    assert [m["path"] for m in found] == ["pets/has.png", "pets/not.png"]
    assert found[0]["box"] == [70, 70, 20, 20]
    assert search() == found and len(proposed) == 2  # the second search was kept
    assert (tmp_path / f"pets/.embeddings/{CACHE_AS}/has.png.npz").is_file()


def test_near_copies_of_a_box_are_dropped_and_two_rankings_weigh_equally() -> None:
    assert distinct([(0, 0, 50, 50), (1, 1, 50, 50), (60, 60, 90, 90)]) == [
        (0, 0, 50, 50),
        (60, 60, 90, 90),
    ]
    region = [{"path": "a", "score": 0.9}, {"path": "b", "score": 0.5}, {"path": "c", "score": 0.1}]
    photo = [
        {"path": "b", "score": 0.52},
        {"path": "c", "score": 0.51},
        {"path": "a", "score": 0.50},
    ]
    # Scores count by their place in their own spread, not by their size.
    assert [m["path"] for m in mixed(region, photo, 10)] == ["b", "a", "c"]
    assert mixed([], photo, 2) == photo[:2]


def test_a_search_is_given_the_boxes_on_its_examples(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["starfish", "shark"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    first = client.get(f"{url}/images/0").json()["path"]
    box = {"class_name": "starfish", "x": 1, "y": 2, "width": 30, "height": 20}
    other = {**box, "class_name": "shark", "x": 5}
    client.put(f"{url}/images/0", json={"boxes": [box, other], "done": True})

    params = {"folder": "pets", "examples": [first], "classes": ["starfish"]}
    job = client.post("/api/jobs", json={"kind": "similar", "params": params}).json()

    assert job["params"]["example_boxes"] == {first: [[1, 2, 30, 20]]}
