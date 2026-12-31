import pytest
from src import sidecars


def test_label_files_match_with_and_without_a_source() -> None:
    files = ["a.txt", "a.tagger.json", "a.jpg", "ab.txt", "a.md", "b.original.txt"]

    assert sidecars.match(["a.jpg", "b.png"], files) == {
        "a.jpg": [("a.txt", ""), ("a.tagger.json", "tagger")],
        "b.png": [("b.original.txt", "original")],
    }


def test_an_image_whose_name_has_a_dot_keeps_its_own_label_file() -> None:
    found = sidecars.match(["a.jpg", "a.v2.jpg"], ["a.v2.txt"])

    assert found == {"a.v2.jpg": [("a.v2.txt", "")]}


def test_text_labels_keep_their_category(tmp_path) -> None:
    path = tmp_path / "x.txt"
    path.write_text("general:cat, indoor,\nmeta:high res\n")

    assert sidecars.read_labels(path) == {"general:cat", "indoor", "meta:high res"}


def test_an_unknown_json_layout_is_refused(tmp_path) -> None:
    path = tmp_path / "x.json"
    path.write_text('{"objects": [{"name": "cat"}]}')

    with pytest.raises(ValueError):
        sidecars.read_labels(path)
