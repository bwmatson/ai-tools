"""photo-studio's compose service, live and dev, from `docker compose config` alone."""


def test_the_web_app_publishes_7710_live_and_7810_dev(live_config: dict, dev_config: dict) -> None:
    for config, port in ((live_config, 7710), (dev_config, 7810)):
        service = config["services"]["photo-studio-web"]
        assert [int(p["published"]) for p in service["ports"]] == [port]
        assert [p["target"] for p in service["ports"]] == [7710]


def test_photo_studio_is_a_static_app_with_no_backend(live_config: dict) -> None:
    # Frame detection runs in the browser (packages/photo-core).
    others = [n for n in live_config["services"] if n.startswith("photo-studio")]
    assert others == ["photo-studio-web"]
    assert "depends_on" not in live_config["services"]["photo-studio-web"]
