"""asr-svc's compose service, live and dev, from `docker compose config` alone."""

import pytest

LIVE_PORT = 7700
DEV_PORT = 7800


@pytest.fixture(params=["live_config", "dev_config"])
def asr(request: pytest.FixtureRequest) -> dict:
    return request.getfixturevalue(request.param)["services"]["asr-svc"]


def test_asr_svc_reserves_a_gpu(asr: dict) -> None:
    devices = asr["deploy"]["resources"]["reservations"]["devices"]

    assert any("gpu" in d["capabilities"] for d in devices)


def test_asr_svc_has_a_memory_limit(asr: dict) -> None:
    limits = asr.get("deploy", {}).get("resources", {}).get("limits", {})
    limit = asr.get("mem_limit") or limits.get("memory")

    assert limit and int(limit) > 0


def test_asr_svc_health_check_calls_health_on_its_own_port(asr: dict) -> None:
    command = " ".join(asr["healthcheck"]["test"])

    assert f"localhost:{LIVE_PORT}/health" in command


def test_asr_svc_listens_on_the_port_it_publishes(asr: dict) -> None:
    assert asr["environment"]["PORT"] == str(LIVE_PORT)
    assert [p["target"] for p in asr["ports"]] == [LIVE_PORT]


def test_asr_svc_is_on_shared_infra_as_asr_svc(asr: dict) -> None:
    assert "asr-svc" in asr["networks"]["shared-infra"]["aliases"]


def test_asr_svc_builds_with_the_ssh_agent(asr: dict) -> None:
    # The image fetches shared-infra's `shared` package, a git dependency over SSH.
    assert "default" in asr["build"]["ssh"]


def test_live_asr_svc_caches_models_in_the_machines_hugging_face_cache(live_config: dict) -> None:
    asr = live_config["services"]["asr-svc"]

    assert [(v["type"], v["source"], v["target"]) for v in asr["volumes"]] == [
        ("bind", "/srv/hf-cache-placeholder", asr["environment"]["HF_HUB_CACHE"])
    ], "live, the models sit in the one cache HF_CACHE_DIR names, at HF_HUB_CACHE"


def test_dev_asr_svc_caches_models_in_its_own_named_volume(dev_config: dict) -> None:
    asr = dev_config["services"]["asr-svc"]

    # The source is project-prefixed in the merged config.
    assert [
        (v["type"], v["source"].endswith("hf-hub-cache"), v["target"]) for v in asr["volumes"]
    ] == [("volume", True, asr["environment"]["HF_HUB_CACHE"])], (
        "the dev stack must never write into the machine's own cache"
    )


@pytest.mark.parametrize(("config", "port"), [("live_config", LIVE_PORT), ("dev_config", DEV_PORT)])
def test_asr_svc_publishes_its_host_port(
    config: str, port: int, request: pytest.FixtureRequest
) -> None:
    service = request.getfixturevalue(config)["services"]["asr-svc"]

    assert [int(p["published"]) for p in service["ports"]] == [port]
