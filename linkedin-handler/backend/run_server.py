"""Desktop backend runner for development and packaged Windows execution."""

from __future__ import annotations

import os

import uvicorn

from handler_app.config import get_desktop_settings
from handler_app.main import create_desktop_app


def main() -> None:
    settings = get_desktop_settings()
    host = os.environ.get("LINKEDIN_HANDLER_HOST", settings.linkedin_handler_host)
    port = int(os.environ.get("LINKEDIN_HANDLER_PORT", str(settings.linkedin_handler_port)))
    app = create_desktop_app(enable_scheduler=True)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
