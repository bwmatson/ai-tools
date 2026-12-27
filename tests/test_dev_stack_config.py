"""ai-tools' dev stack's merged compose config cannot collide with the live stack.

`scripts/dev-stack.sh` runs docker-compose.yml plus the docker-compose.dev.yml
override under its own compose project, `ai-tools-dev`, attached to shared-infra's
dev network rather than the live one. Everything is checked from `docker compose
config` alone — nothing is started — so a mistake in the override fails in CI
instead of recreating a live container.
"""

from pathlib import Path

import pytest

LIVE_PORTS = range(7700, 7800)
DEV_PORTS = range(7800, 7900)
CHECKOUT = Path(__file__).resolve().parents[1]


def _published(config: dict) -> set[int]:
    return {
        int(p["published"])
        for service in config["services"].values()
        for p in service.get("ports", [])
    }


def test_live_ports_stay_in_the_live_block(live_config: dict) -> None:
    ports = _published(live_config)

    assert ports
    assert all(p in LIVE_PORTS for p in ports)


def test_dev_ports_stay_in_the_dev_block(dev_config: dict) -> None:
    ports = _published(dev_config)

    assert ports
    assert all(p in DEV_PORTS for p in ports)


def test_dev_ports_are_the_live_ports_plus_a_hundred(live_config: dict, dev_config: dict) -> None:
    assert {p + 100 for p in _published(live_config)} == _published(dev_config)


def test_dev_stack_names_no_container(dev_config: dict) -> None:
    named = [name for name, s in dev_config["services"].items() if s.get("container_name")]

    assert named == []


def test_dev_stack_attaches_to_the_dev_network_not_the_live_one(dev_config: dict) -> None:
    assert dev_config["networks"]["shared-infra"]["name"] == "shared-infra-dev"


def test_live_stack_attaches_to_the_live_network(live_config: dict) -> None:
    network = live_config["networks"]["shared-infra"]

    assert network["name"] == "shared-infra"
    assert network["external"] is True


@pytest.mark.parametrize("config", ["live_config", "dev_config"])
def test_no_service_binds_a_checkout_directory_for_runtime_data(
    config: str, request: pytest.FixtureRequest
) -> None:
    services = request.getfixturevalue(config)["services"]

    binds = [
        v["source"]
        for s in services.values()
        for v in s.get("volumes", [])
        if v["type"] == "bind"
        and not v["source"].startswith("/srv/")
        # Read-only input from outside the checkout (the photo folders) is not runtime data.
        and not (v.get("read_only") and not Path(v["source"]).is_relative_to(CHECKOUT))
    ]
    assert binds == []


def test_the_dev_labelling_app_never_touches_the_live_labels(
    live_config: dict, dev_config: dict
) -> None:
    databases = [
        config["services"]["object-detector"]["environment"]["DB_NAME"]
        for config in (live_config, dev_config)
    ]

    assert databases == ["objectdetector", "objectdetector_dev"]


def test_the_labelling_app_has_no_login_so_only_this_machine_reaches_it(
    live_config: dict, dev_config: dict
) -> None:
    for config in (live_config, dev_config):
        [port] = config["services"]["object-detector"]["ports"]
        assert port["host_ip"] == "127.0.0.1"


def test_dev_otlp_goes_to_the_dev_tempo(dev_config: dict) -> None:
    endpoint = dev_config["services"]["asr-svc"]["environment"]["OTEL_EXPORTER_OTLP_ENDPOINT"]

    assert endpoint.endswith(":14318")
