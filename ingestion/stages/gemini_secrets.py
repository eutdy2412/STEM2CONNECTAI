"""Resolve the Gemini API key from local or Streamlit-hosted secrets."""

import importlib
import os
import re
from pathlib import Path

try:
    tomllib = importlib.import_module("tomllib")
except ImportError:
    try:
        tomllib = importlib.import_module("tomli")
    except ImportError:
        tomllib = None


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
PROJECT_SECRETS_PATH = PROJECT_FOLDER / ".streamlit" / "secrets.toml"
USER_SECRETS_PATH = Path.home() / ".streamlit" / "secrets.toml"
SECRET_NAME = "GEMINI_API_KEY"


def _validated_key(value, source):
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(
            "{} must contain a non-empty {} string".format(source, SECRET_NAME)
        )

    key = value.strip()
    if len(key.splitlines()) != 1:
        raise RuntimeError("{} must be a single-line secret".format(SECRET_NAME))
    return key


def _read_simple_toml_secret(contents):
    """Read the documented one-line top-level string form without TOML packages."""
    for line in contents.splitlines():
        stripped_line = line.lstrip()
        if stripped_line.startswith("["):
            break
        if not stripped_line or stripped_line.startswith("#"):
            continue

        name, separator, raw_value = line.partition("=")
        if not separator or name.strip() != SECRET_NAME:
            continue

        value_match = re.fullmatch(
            r"""(?P<quote>["'])(?P<value>[^\\\r\n]*?)(?P=quote)\s*(?:\#.*)?""",
            raw_value.strip(),
        )
        if value_match is None:
            raise RuntimeError(
                "{} must be a single-line quoted TOML string".format(SECRET_NAME)
            )
        return value_match.group("value")
    return None


def _read_toml_secret(secret_path):
    if not secret_path.is_file():
        return None

    try:
        contents = secret_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise RuntimeError(
            "Could not read {}. Check that the secrets file is accessible UTF-8."
            .format(secret_path)
        ) from error

    try:
        if tomllib is not None:
            secrets = tomllib.loads(contents)
            value = secrets.get(SECRET_NAME)
        else:
            value = _read_simple_toml_secret(contents)
    except (ValueError, SyntaxError) as error:
        raise RuntimeError(
            "{} is not valid TOML. Check the {} entry."
            .format(secret_path, SECRET_NAME)
        ) from None

    if value is None:
        return None
    return _validated_key(value, str(secret_path))


def _read_streamlit_secret():
    try:
        st = importlib.import_module("streamlit")
    except ImportError:
        return None

    try:
        value = st.secrets.get(SECRET_NAME)
    except FileNotFoundError:
        return None

    if value is None:
        return None
    return _validated_key(value, "Streamlit secrets")


def get_gemini_api_key() -> str:
    """Return the configured Gemini key without displaying or logging it.

    Precedence is process environment, project TOML, user TOML, then
    ``st.secrets``. The project file therefore overrides the user file, in
    line with Streamlit's local secrets precedence. Streamlit Community Cloud
    secrets are read only from server-side ``st.secrets``; configuring a local
    file does not make it available to a hosted app.
    """
    env_key = os.environ.get(SECRET_NAME)
    if env_key is not None and env_key.strip():
        return _validated_key(env_key, SECRET_NAME)

    for secret_path in (PROJECT_SECRETS_PATH, USER_SECRETS_PATH):
        key = _read_toml_secret(secret_path)
        if key is not None:
            return key

    key = _read_streamlit_secret()
    if key is not None:
        return key

    raise RuntimeError(
        "Gemini API key is not configured. Set GEMINI_API_KEY in the process "
        "environment, add it to .streamlit/secrets.toml or "
        "~/.streamlit/secrets.toml for local use, or enter it in the "
        "Streamlit Community Cloud Secrets settings for the hosted app. "
        "Local files are not uploaded to Streamlit Cloud."
    )
