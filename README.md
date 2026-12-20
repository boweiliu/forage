# Forage

## Sapiens Hackathon

- December 5, 2026
- Names of contributors: Bowei and LuggageWizard
- Track: Thinking

## Run locally

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From this repository's root, run:

```sh
uv sync --locked
uv run --no-sync python app.py
```

Open [localhost:8123](http://127.0.0.1:8123/). To use another port, set `FORAGE_PORT` before starting the app.

## Project layout

- `app.py` defines the Flask routes, including the health check at `/health`.
- `templates/` contains the pages.
- `app.toml` describes the app to Imbue Studio. You can run Forage locally without Studio.

## License

Forage is distributed under the [MIT License](LICENSE).
