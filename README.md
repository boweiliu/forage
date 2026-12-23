# Forage

## Sapiens Hackathon

- December 5, 2026
- Names of contributors: Bowei and LuggageWizard
- Track: Thinking

Forage is an early prototype for helping students meet outside their usual circles. The idea is to bring a small group together for one new experience each week.

The `main` branch holds only that first prototype: a landing page and two alternate designs. The signup form is a demo and doesn't send or store email addresses. Everything built since lives on its own branch of this repository, listed next.

## Where everything is (snapshot, 2026-12-06)

This is a snapshot, written quickly while several people and agents work in parallel. Branch heads keep moving, so treat the short commit ids as "as of this snapshot" and check the branch itself for what is current. We expect to tidy this up soon.

| Branch | What it is | Data |
| --- | --- | --- |
| [`forage-v2`](https://github.com/boweiliu/forage/tree/forage-v2) (`10a707f`) | The current direction, built from LuggageWizard's design. Floating category bubbles, sized by how well each category fits you. One suggestion fills the screen at a time: check to sign up, X for the next one. Preferences are sliders, not toggles. 20 categories. A browser-only copy that runs without the server (choices stay in the viewer's browser): <https://claude.ai/artifact/FYAVzEJ8sW5fJAWo3RmH5R> | Invented sample events (Bay Area, Dec 7-20 2026) and one sample person |
| [`product-surface-mine`](https://github.com/boweiliu/forage/tree/product-surface-mine) (`837dc80`) | "Forage feature", the mock-data version. The full set of about a dozen product screens: entry screens for new, returning and site-owner visitors, feed, source, record, thread, settings, claim, interested. This is the earlier state of `product-surface` below: its history is a prefix of that branch, kept as its own branch so the mock-data version stays runnable. | Invented sample data |
| [`product-surface`](https://github.com/boweiliu/forage/tree/product-surface) (`ab59557`) | "Forage feature", the real-data version. Continues from `product-surface-mine` (`837dc80` is part of this branch): events read from Luma plus a hand-written catalog, one-field sign-in, per-person saves and threads, welcome emails and texts, and a container build for deployment. Some screens only open after signing in. Public copy: <https://forage.oh.bowei.in/> | Real events and catalog; email and text sending needs provider keys |
| [`social-components`](https://github.com/boweiliu/forage/tree/social-components) (`cdf3f5b`) | Prototype social components on one record set: four views (by person, by experience, by idea, a flow diagram) and three ways into a topic you were not looking for. The app is in `components/`. | Invented sample data |
| [`feature/landing-page-concepts`](https://github.com/boweiliu/forage/tree/feature/landing-page-concepts) (`af70bec`) | Landing page concepts. The "Another side" concept is published with GitHub Pages: <https://boweiliu.github.io/forage/forage-v1-landing-page/> | None |
| [`monothinker`](https://github.com/boweiliu/forage/tree/monothinker) (`aecf70c`), [`monothinker-demo`](https://github.com/boweiliu/forage/tree/monothinker-demo) (`3cb41ba`), [`feedprint`](https://github.com/boweiliu/forage/tree/feedprint) (`f5cfd42`) | Monothinker, a separate idea that links back to Forage: record twenty seconds of your feed, get a 0-100 score for how monothinker it is, and share the result as a post with an emoji strip and a link. `monothinker` is the app (in the `monothinker/` folder). `monothinker-demo` replays one captured reading so it can be shown without the wait. `feedprint` is the same line one commit earlier; the branch kept the app's first name. | Reads your own recording; the demo uses one captured reading |

Each branch except `social-components` and `monothinker` keeps its app at the repository root and starts the same way as `main` (below). `social-components` runs from `components/`, and `monothinker` from `monothinker/`; read the README in that folder.

Not in this repository: the screen map that shows how the Forage screens connect to each other, which lives in a separate private repository, `forage-dev-review`.

Loose end: the Monothinker app also exists as a second copy inside the Imbue Studio workspace where it is being built. The two copies differ in layout and have not been merged into one.

## Run `main` locally

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From this repository's root, run:

```sh
uv sync --locked
uv run --no-sync python app.py
```

Open [localhost:8123](http://127.0.0.1:8123/). To use another port, set `FORAGE_PORT` before starting the app.

## Project layout (`main`)

- `app.py` defines the Flask routes, including the health check at `/health`.
- `templates/` contains the landing page and its alternate designs.
- `app.toml` describes the app to Imbue Studio. You can run Forage locally without Studio.

## License

Forage is distributed under the [MIT License](LICENSE).
