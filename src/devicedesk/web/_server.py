import uvicorn

from devicedesk.booking import system_clock
from devicedesk.layout import LayoutError
from devicedesk.ops import configure_logging, migrate
from devicedesk.web._app import create_app
from devicedesk.web._settings import SettingsError, settings_from_environment


def main() -> None:
    try:
        settings = settings_from_environment()
        configure_logging(settings.git_sha)
        settings.database_path.parent.mkdir(parents=True, exist_ok=True)
        migrate(settings.database_path)
        app = create_app(settings, system_clock)
    except (SettingsError, LayoutError) as error:
        raise SystemExit(f"DeviceDesk can't start: {error}") from error
    uvicorn.run(app, host=settings.host, port=settings.port, log_config=None)
