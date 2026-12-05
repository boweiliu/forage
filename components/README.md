# Forage social components

Prototype surfaces for the social side of Forage, built on one set of records: everybody in
the cast tries something, and after each one leaves behind the idea they came away with, what
it connected to in their own work, and the question it left them.

The same records are cut four ways, and the point of the folder is that the four look
nothing alike:

| View | Shape | The question it answers |
| --- | --- | --- |
| `/person` | a rail with depth | Who is this person becoming? |
| `/site` | convergence first, evidence folded away | What does this experience reliably do to people? |
| `/concept` | a table of interpreters | What does this idea mean to someone in another field? |
| `/map` | a flow diagram | Where does this lead, and what is nobody connecting? |

## Running it

```bash
uv sync --locked
uv run --no-sync python app.py
```

Then open <http://127.0.0.1:8125/>. Set `FORAGE_COMPONENTS_PORT` for another port.

## What is real and what is not

`seed.json` is invented sample data: 34 artifacts, 12 people, 6 experiences, 7 ideas. One of
the ideas (`chance`) deliberately has nothing attached to it, so the gap shows up in the flow
view rather than being described.

The one thing that really persists is a note you add yourself on an experience page; it is
written to `data/notes.json` and appears in that experience's readings immediately. Nothing
here talks to a database, an account, or any outside service.
