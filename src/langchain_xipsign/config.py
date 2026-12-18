"""The package's defaults: the one place each is set, which a toolkit may replace with its own."""

from typing import Final

EXPIRY_DAYS: Final = 14
"""
How many days an envelope send_envelope sends runs, where the model names no expiry and the toolkit
was given no `expiry_days`: what XipSign's web app starts at.
"""
