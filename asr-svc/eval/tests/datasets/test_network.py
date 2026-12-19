"""With the socket guard on, selection and the access check reach only the fake hub."""

import socket

import pytest
from eval.datasets.access import check_access
from eval.datasets.selection import select_clips
from fakes.dataset_config import make_config, make_entry
from fakes.fake_hub import FakeHub, diarization_row

ENTRY = make_entry(gated=True)
CONFIG = make_config([ENTRY])


def test_the_guard_refuses_a_connection_off_the_machine_and_records_it(socket_guard):
    with pytest.raises(OSError):
        socket.create_connection(("203.0.113.7", 80), timeout=1)

    assert socket_guard.refused == [("203.0.113.7", 80)]


def test_the_access_check_and_the_selection_make_no_outbound_connection(socket_guard):
    hub = FakeHub({ENTRY.id: [diarization_row("row-0", 20), diarization_row("row-1", 40)]})

    check = check_access([ENTRY], hub, "hf_not-a-real-token")
    clips = select_clips(CONFIG, ENTRY, CONFIG.profiles["quick"], hub)

    assert check.usable == (ENTRY,)
    assert len(clips) == 2
    assert hub.access_checked == [ENTRY.id]
    assert socket_guard.refused == []
