from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    port: int = 7730
    # Photos are read from here and never written to.
    images_root: Path = Path("/images")
    # Comma separated, relative to images_root: never listed, read or served.
    excluded_folders: str = ""
    # The box-tightening model (SAM 2.1 tiny, ONNX); the image has it built in.
    sam_dir: Path = Path("/app/sam")
    # The built web app; served when the folder exists.
    web_dir: Path = Path("/app/web")
    # Host names the app answers to. It has no login, so a page on another site
    # must not reach it by pointing its own name at 127.0.0.1.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "objectdetector"
    db_user: str = "objectdetector"
    postgres_password: SecretStr = SecretStr("")
