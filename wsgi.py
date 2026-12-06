"""Entry point for a production web server: `waitress-serve wsgi:app`."""

from app import app, init_storage

init_storage()
