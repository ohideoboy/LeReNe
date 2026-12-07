"""Serve the custom app logo and browser favicon from the local logos/ folder.

Call register(app, key) once after creating the Flask app. The SVG lives in
logos/<key>.svg next to the app, so each app copy carries its own branding.
"""
import os
from flask import send_from_directory

_LOGO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logos")


def register(app, key):
    """Add /app-logo.svg and /favicon.svg routes to the Flask app."""
    filename = key + ".svg"

    @app.route("/app-logo.svg")
    def app_logo():
        return send_from_directory(_LOGO_DIR, filename, mimetype="image/svg+xml")

    @app.route("/favicon.svg")
    def favicon():
        return app_logo()
