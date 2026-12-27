import uvicorn

from src.app import create_app
from src.postgres import PostgresStore
from src.settings import Settings


def main() -> None:
    settings = Settings()
    store = PostgresStore(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.postgres_password.get_secret_value(),
    )
    store.migrate()
    # All interfaces inside the container; compose publishes it on loopback only.
    uvicorn.run(create_app(settings, store), host="0.0.0.0", port=settings.port)


if __name__ == "__main__":
    main()
