from fastapi.testclient import TestClient

BOX = {"class_name": "starfish", "x": 1, "y": 2, "width": 30, "height": 20}


def test_photos_are_offered_by_the_classes_boxed_on_them(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["starfish", "shark"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    first = client.get(f"{url}/images/0").json()["path"]
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    # A suggestion nobody has accepted says nothing about the photo.
    guess = {**BOX, "class_name": "shark"}
    client.put(f"{url}/images/1/suggestions", json={"boxes": [guess]})

    offered = dict(client.get("/api/folders/classes", params={"path": "pets"}).json())
    images = client.get("/api/folders/images", params={"path": "pets", "label": "starfish"}).json()

    assert offered["starfish"] >= 1 and "shark" not in offered
    assert first in images

    # Pick by label sees them too, and can make a project of them.
    summary = client.get("/api/folders/labels", params={"path": "pets"}).json()
    assert "drawn here" in summary["sources"] and "starfish" in dict(summary["labels"])
    drawn = {"labels": ["starfish"], "sources": ["drawn here"]}
    picked = client.post(
        "/api/projects",
        json={"name": "q", "folder": "pets", "classes": ["starfish"], "filter": drawn},
    ).json()
    assert picked["images"] == 1
