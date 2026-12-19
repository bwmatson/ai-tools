"""A dataset the token cannot read stops the run before any audio is fetched."""

import pytest
from eval.cli import main
from eval.datasets.access import InaccessibleDataset, check_access
from fakes.dataset_config import make_entry, valid_dataset, write_config
from fakes.fake_hub import FakeHub, diarization_row

CALLHOME = make_entry(gated=True)
AMI = make_entry(id="diarizers-community/ami", revision="d" * 40, licence="CC BY 4.0")
ROWS = {CALLHOME.id: [diarization_row("row-0", 20)], AMI.id: [diarization_row("row-0", 20)]}
CARD_URL = f"https://huggingface.co/datasets/{CALLHOME.id}"
TOKEN = "hf_not-a-real-token"

# (token, hub arguments, the cause the message has to name)
CASES = {
    "no token": (None, {"gated": [CALLHOME.id]}, "no token"),
    "terms not accepted": (TOKEN, {"gated": [CALLHOME.id]}, "terms not accepted"),
    "revision not found": (
        TOKEN,
        {"missing": [(CALLHOME.id, CALLHOME.revision)]},
        "revision not found",
    ),
}
CAUSES = pytest.mark.parametrize(("token", "hub_args", "cause"), CASES.values(), ids=CASES.keys())


def _assert_names_everything(message: str, cause: str) -> None:
    assert CALLHOME.id in message
    assert cause in message.lower()
    assert CARD_URL in message
    assert "HF_TOKEN" in message


@CAUSES
def test_an_unreadable_dataset_raises_one_error_naming_what_the_person_needs(
    token, hub_args, cause
):
    hub = FakeHub(ROWS, **hub_args)

    with pytest.raises(InaccessibleDataset) as error:
        check_access([CALLHOME, AMI], hub, token)

    _assert_names_everything(str(error.value), cause)
    assert hub.rows_requested == []


@pytest.mark.parametrize(
    ("hub_args", "cause"),
    [
        ({"not_found": [CALLHOME.id]}, "not found"),
        ({"unreachable": [CALLHOME.id]}, "unreachable"),
    ],
)
def test_a_wrong_id_or_an_unreachable_hub_gives_the_same_named_error(hub_args, cause):
    hub = FakeHub(ROWS, **hub_args)

    with pytest.raises(InaccessibleDataset) as error:
        check_access([CALLHOME], hub, TOKEN)

    _assert_names_everything(str(error.value), cause)


def test_a_missing_revision_error_names_the_pinned_revision():
    hub = FakeHub(ROWS, missing=[(CALLHOME.id, CALLHOME.revision)])

    with pytest.raises(InaccessibleDataset) as error:
        check_access([CALLHOME], hub, TOKEN)

    assert CALLHOME.revision in str(error.value)


@CAUSES
def test_run_exits_4_with_the_message_and_downloads_no_audio(
    ready_service, tmp_path, monkeypatch, capsys, token, hub_args, cause
):
    config = write_config(
        tmp_path / "config.toml",
        [valid_dataset(gated=True), valid_dataset(id=AMI.id, revision=AMI.revision)],
    )
    if token is None:
        monkeypatch.delenv("HF_TOKEN", raising=False)
    else:
        monkeypatch.setenv("HF_TOKEN", token)
    hub = FakeHub(ROWS, **hub_args)

    code = main(["run", "--config", str(config)], hub=hub)

    captured = capsys.readouterr()
    assert code == 4
    _assert_names_everything(captured.err, cause)
    assert token is None or token not in captured.out + captured.err
    assert hub.rows_requested == []


def test_skip_inaccessible_turns_the_error_into_a_not_run_entry():
    hub = FakeHub(ROWS, gated=[CALLHOME.id])

    check = check_access([CALLHOME, AMI], hub, TOKEN, skip_inaccessible=True)

    assert check.usable == (AMI,)
    (not_run,) = check.not_run
    assert not_run.dataset_id == CALLHOME.id
    assert not_run.cause == "terms not accepted"
    assert CARD_URL in not_run.reason
    assert hub.rows_requested == []


def test_an_unverified_entry_is_skipped_without_asking_the_hub():
    unverified = make_entry(id="diarizers-community/voxconverse", verified=False)
    hub = FakeHub({**ROWS, unverified.id: []})

    check = check_access([unverified, AMI], hub, TOKEN)

    assert check.usable == (AMI,)
    (not_run,) = check.not_run
    assert (not_run.dataset_id, not_run.cause) == (unverified.id, "unverified")
    assert hub.access_checked == [AMI.id]


def test_include_unverified_runs_the_entry():
    unverified = make_entry(id="diarizers-community/voxconverse", verified=False)
    hub = FakeHub({**ROWS, unverified.id: []})

    check = check_access([unverified, AMI], hub, TOKEN, include_unverified=True)

    assert check.usable == (unverified, AMI)
    assert check.not_run == ()


def test_readable_datasets_pass_without_a_token_when_not_gated():
    hub = FakeHub(ROWS)

    check = check_access([AMI], hub, None)

    assert check.usable == (AMI,)
    assert check.not_run == ()
