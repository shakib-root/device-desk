import uvicorn

from devicedesk.booking import system_clock
from devicedesk.layout import LayoutError
from devicedesk.web._app import create_app
from devicedesk.web._settings import SettingsError, settings_from_environment


def main() -> None:
    try:
        settings = settings_from_environment()
        app = create_app(settings, system_clock)
    except (SettingsError, LayoutError) as error:
        raise SystemExit(f"DeviceDesk can't start: {error}") from error
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
