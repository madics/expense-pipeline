"""Text normalisation used when comparing values from different sources."""

import re
import unicodedata


def normalize(value: str) -> str:
    """Lower-case, strip accents and punctuation, and collapse whitespace."""
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[\W_]+", " ", without_accents).split())
