"""`run` and `check` ask the service before any work: `/health`, then `/v1/models` with the key."""

import pytest
from eval.cli import main
from fakes.probe_service import SERVICE_KEY, ProbeService, closed_port_url, serving

WRONG_KEY = "not-the-services-key-1d09"
COMMANDS = pytest.mark.parametrize("command", ["run", "check"])


@COMMANDS
def test_a_closed_port_exits_3_naming_the_url_and_the_variable(
    monkeypatch, results_dir, capsys, command
):
    url = closed_port_url()
    monkeypatch.setenv("ASR_EVAL_URL", url)
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)

    code = main([command])

    err = capsys.readouterr().err
    assert code == 3
    assert url in err
    assert "ASR_EVAL_URL" in err


@COMMANDS
def test_a_rejected_key_exits_3_without_echoing_it(monkeypatch, results_dir, capsys, command):
    monkeypatch.setenv("ASR_EVAL_API_KEY", WRONG_KEY)
    with serving(ProbeService()) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)

        code = main([command])

    captured = capsys.readouterr()
    assert code == 3
    assert "the service rejected ASR_EVAL_API_KEY" in captured.err
    assert WRONG_KEY not in captured.out + captured.err
    assert service.requested == ["/health", "/v1/models"]


@COMMANDS
def test_a_service_still_loading_exits_3_before_asking_for_models(
    monkeypatch, results_dir, capsys, command
):
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)
    with serving(ProbeService(ready=False)) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)

        code = main([command])

    assert code == 3
    assert "models are still loading" in capsys.readouterr().err
    assert service.requested == ["/health"]


@COMMANDS
def test_a_service_that_is_not_ours_is_not_called_loading(
    monkeypatch, results_dir, capsys, command
):
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)
    with serving(ProbeService(health_status=404)) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)

        code = main([command])

    err = capsys.readouterr().err
    assert code == 3
    assert "still loading" not in err
    assert "404" in err
    assert "ASR_EVAL_URL" in err
    assert service.requested == ["/health"]


@COMMANDS
@pytest.mark.parametrize("body", [b"<html>not a model list</html>", b'{"models": []}'])
def test_a_models_reply_that_is_not_a_model_list_exits_3_with_one_line(
    monkeypatch, results_dir, capsys, command, body
):
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)
    with serving(ProbeService(models_body=body)) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)

        code = main([command])

    err = capsys.readouterr().err
    assert code == 3
    assert err.count("\n") == 1
    assert service.url in err


def test_a_ready_service_reports_the_model_ids_and_revisions(ready_service, capsys):
    code = main(["check"])

    output = capsys.readouterr().out
    assert code == 0
    assert "nvidia/asr-model" in output
    assert "a" * 40 in output
    assert "nvidia/diarizer-model" in output
    assert "b" * 40 in output
    assert ready_service.requested == ["/health", "/v1/models"]
