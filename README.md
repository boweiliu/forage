# Forage

Forage is a placeholder for future development. The Flask app in `app.py` serves the page in `templates/index.html` at `/` and a health check at `/health`. It stores no data.

Run `uv sync --locked` in this directory, then run `.venv/bin/python app.py` and visit `http://127.0.0.1:8123/`. Set `FORAGE_PORT` to use a different port if Studio is already running Forage.

In Studio, the workspace's `system/supervisord.conf.d/forage.conf` runs this app from `.external_worktrees/forage/`. Keep app code in this project and use the workspace configuration only to wire it into Studio.
