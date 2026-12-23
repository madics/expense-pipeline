"""Exceptions that separate run-ending failures from single-claim failures."""


class FatalError(Exception):
    """The run cannot continue; the message is shown to the user."""


class ExtractionError(Exception):
    """One document could not be processed; its claim goes to manual review."""
