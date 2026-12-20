# Forage

## Sapiens Hackathon

- December 5, 2026
- Names of contributors: Bowei and LuggageWizard
- Track: Thinking

Forage is an early prototype for helping students meet outside their usual circles. The idea is to bring a small group together for one new experience each week.

The prototype includes a landing page and two alternate designs. The signup form is a demo and doesn't send or store email addresses.

## Run locally

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From this repository's root, run:

```sh
uv sync --locked
uv run --no-sync python app.py
```

Open [localhost:8123](http://127.0.0.1:8123/). To use another port, set `FORAGE_PORT` before starting the app.

## Project layout

- `app.py` defines the Flask routes, including the health check at `/health`.
- `templates/` contains the landing page and its alternate designs.
- `app.toml` describes the app to Imbue Studio. You can run Forage locally without Studio.

## License

Forage is distributed under the [MIT License](LICENSE).
