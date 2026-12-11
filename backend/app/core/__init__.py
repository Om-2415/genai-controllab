"""Framework-free core of GenAI ControlLab.

Nothing in this package imports FastAPI or SQLAlchemy. Every module works on
plain dataclasses / dicts so the evaluation, comparison and release-gating
logic can be unit-tested in isolation and reused from the API, the worker and
the CLI.
"""
