"""The environment every spec runs in, which conftest.py makes and this keeps honest."""

import os

from no_credentials import credential_shaped, strip


def test_the_environment_holds_no_variable_shaped_like_a_credential_or_named_for_xipsign() -> None:
    assert [name for name in os.environ if credential_shaped(name)] == []


def test_strip_loses_a_key_a_token_and_the_xipsign_variables_and_keeps_the_rest() -> None:
    env = {
        "XIPSIGN_KEY": "stand-in",
        "XIPSIGN_BASE_URL": "stand-in",
        "GITHUB_TOKEN": "stand-in",
        "PATH": "/usr/bin",
        "HOME": "/home/someone",
    }

    assert sorted(strip(env)) == ["GITHUB_TOKEN", "XIPSIGN_BASE_URL", "XIPSIGN_KEY"]
    assert env == {"PATH": "/usr/bin", "HOME": "/home/someone"}
