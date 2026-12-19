"""The real hub adapter, against a loopback endpoint speaking the hub's wire shape and a real
`datasets.Dataset` over in-memory WAV bytes."""

import io

import numpy as np
import pytest
import soundfile
from eval.datasets.access import check_access
from eval.datasets.hub import HuggingFaceHub
from fakes.dataset_config import ASR_COLUMNS, make_entry
from fakes.fake_hf_endpoint import FakeHfEndpoint, serving
from fakes.fake_hub import SAMPLE_RATE, tone, wav_bytes

CALLHOME = make_entry(gated=True)
AMI = make_entry(id="diarizers-community/ami", revision="d" * 40)
TOKEN = "hf_not-a-real-token"


def _cause(endpoint: FakeHfEndpoint, entry=CALLHOME, token: str | None = TOKEN) -> str:
    check = check_access([entry], HuggingFaceHub(endpoint.url), token, skip_inaccessible=True)
    (not_run,) = check.not_run
    return not_run.cause


def test_a_gated_dataset_answered_403_gated_repo_is_terms_not_accepted():
    with serving(FakeHfEndpoint(gated=[CALLHOME.id])) as endpoint:
        assert _cause(endpoint) == "terms not accepted"


def test_a_revision_answered_404_revision_not_found_is_revision_not_found():
    missing = [(CALLHOME.id, CALLHOME.revision)]
    with serving(FakeHfEndpoint(missing_revisions=missing)) as endpoint:
        assert _cause(endpoint) == "revision not found"
        assert any(f"/revision/{CALLHOME.revision}" in path for path in endpoint.requested)


def test_a_repository_answered_404_repo_not_found_is_not_found():
    with serving(FakeHfEndpoint(missing_repos=[CALLHOME.id])) as endpoint:
        assert _cause(endpoint) == "not found"


def test_a_hub_answering_500_is_unreachable():
    with serving(FakeHfEndpoint(broken=True)) as endpoint:
        assert _cause(endpoint) == "unreachable"


def test_a_hub_nothing_listens_on_is_unreachable():
    with serving(FakeHfEndpoint()) as endpoint:
        url = endpoint.url
    check = check_access([AMI], HuggingFaceHub(url), None, skip_inaccessible=True)

    assert [n.cause for n in check.not_run] == ["unreachable"]


def test_a_readable_dataset_passes_on_200s():
    with serving(FakeHfEndpoint()) as endpoint:
        check = check_access([CALLHOME, AMI], HuggingFaceHub(endpoint.url), TOKEN)

    assert check.usable == (CALLHOME, AMI)
    assert check.not_run == ()


@pytest.fixture
def librispeech_like(monkeypatch):
    """`datasets.load_dataset` swapped for a real Dataset: audio stored as encoded bytes, cast
    to an `Audio` feature, beside the columns LibriSpeech carries."""
    # Without the `eval` extra the library is not installed, and `datasets` finds this test
    # folder instead (an empty namespace package): the real one is what these tests need.
    datasets = pytest.importorskip("datasets")
    if not hasattr(datasets, "Dataset"):
        pytest.skip("the Hugging Face `datasets` library is only installed with --extra eval")
    calls: list[dict] = []
    stored = datasets.Dataset.from_dict(
        {
            "id": ["1-1-0000", "1-1-0001"],
            "audio": [
                {"bytes": wav_bytes(2), "path": None},
                {"bytes": wav_bytes(3), "path": None},
            ],
            "text": ["MISTER QUILTER", "HELLO WORLD"],
            "speaker_id": [1272, 1272],
        }
    ).cast_column("audio", datasets.Audio())

    def load_dataset(*args, **kwargs):
        calls.append({"args": args, **kwargs})
        return stored

    monkeypatch.setattr(datasets, "load_dataset", load_dataset)
    return calls


def test_rows_serve_each_row_with_its_audio_still_encoded_and_its_other_columns(librispeech_like):
    entry = make_entry(
        id="openslr/librispeech_asr", role="asr", columns=ASR_COLUMNS, config_name="clean"
    )

    rows = list(HuggingFaceHub().rows(entry, TOKEN))

    assert [row.row_id for row in rows] == ["00000000", "00000001"]
    first = rows[0].columns
    assert (first["text"], first["speaker_id"], first["id"]) == ("MISTER QUILTER", 1272, "1-1-0000")
    samples, rate = soundfile.read(io.BytesIO(first["audio"]["bytes"]), dtype="float32")
    assert rate == SAMPLE_RATE
    np.testing.assert_allclose(samples, tone(2), atol=1e-3)
    assert librispeech_like[0]["revision"] == entry.revision
    assert librispeech_like[0]["split"] == entry.split
    assert librispeech_like[0]["token"] == TOKEN


def test_row_serves_one_row_by_its_id(librispeech_like):
    entry = make_entry(
        id="openslr/librispeech_asr", role="asr", columns=ASR_COLUMNS, config_name="clean"
    )

    row = HuggingFaceHub().row(entry, "00000001", TOKEN)

    assert row.row_id == "00000001"
    assert row.columns["text"] == "HELLO WORLD"
    assert len(soundfile.read(io.BytesIO(row.columns["audio"]["bytes"]))[0]) == 3 * SAMPLE_RATE
