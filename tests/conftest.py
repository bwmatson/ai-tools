"""Let `yaml.safe_load` read docker-compose.dev.yml, and hand the tests the
merged compose configs.

The dev override uses Compose's `!reset` and `!override` tags, which plain PyYAML
refuses. Reading them as the value they wrap is enough for tests that inspect
the file as written.
"""

from pathlib import Path

import pytest
import yaml
from _compose import DEV_PROJECT, LIVE_PROJECT, compose_config


def _wrapped_value(loader: yaml.SafeLoader, node: yaml.Node) -> object:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


for _tag in ("!reset", "!override"):
    yaml.SafeLoader.add_constructor(_tag, _wrapped_value)


@pytest.fixture(scope="module")
def env_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # Only what the compose files require, so the result depends on the compose
    # files alone — never on a `.env` that happens to sit in the checkout.
    path = tmp_path_factory.mktemp("env") / "required-only.env"
    path.write_text(
        "MANAGED_SERVICES_HOST=managed.invalid\n"
        # The machine's Hugging Face cache, bind-mounted by asr-svc.
        "HF_CACHE_DIR=/srv/hf-cache-placeholder\n"
    )
    return path


@pytest.fixture(scope="module")
def live_config(env_file: Path) -> dict:
    return compose_config("docker-compose.yml", project=LIVE_PROJECT, env_file=env_file)


@pytest.fixture(scope="module")
def dev_config(env_file: Path) -> dict:
    """What `dev-stack.sh up` starts."""
    return compose_config(
        "docker-compose.yml", "docker-compose.dev.yml", project=DEV_PROJECT, env_file=env_file
    )
