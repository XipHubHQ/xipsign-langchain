"""
Every spec runs with no credential, on every machine. pytest loads conftest.py before any spec file,
and conftest.py calls `strip` on the environment: anything in it shaped like a credential, or named
for XipSign, goes, and test_no_credentials.py keeps saying so.
"""

import re
from collections.abc import MutableMapping

_SECRET = re.compile(
    r"(TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH|APIKEY|API_KEY|_KEY$|_KEYS$|COOKIE|PRIVATE)",
    re.IGNORECASE,
)
"""Names that are a secret in themselves, in any case."""

_XIPSIGN = re.compile(r"^XIPSIGN_", re.IGNORECASE)
"""Names that are XipSign's own, such as XIPSIGN_KEY."""


def credential_shaped(name: str) -> bool:
    """True where a spec process has no business carrying the variable."""
    return _SECRET.search(name) is not None or _XIPSIGN.search(name) is not None


def strip(env: MutableMapping[str, str]) -> list[str]:
    """Removes every such variable from `env`, answering the names it removed."""
    removed = [name for name in env if credential_shaped(name)]
    for name in removed:
        del env[name]
    return removed
