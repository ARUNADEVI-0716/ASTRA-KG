"""Read and validate Neo4j settings without making a connection."""

from dataclasses import dataclass, field
from os import environ
from pathlib import Path
import re
from urllib.parse import urlsplit

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
SETTINGS = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE")
SCHEMES = {"bolt", "bolt+s", "bolt+ssc", "neo4j", "neo4j+s", "neo4j+ssc"}


class ConfigError(ValueError):
    """A configuration issue safe to display without including entered values."""


def validate_uri(uri):
    try:
        parsed = urlsplit(uri)
        valid = (parsed.scheme in SCHEMES and parsed.hostname and parsed.username is None
                 and parsed.password is None and parsed.path in {"", "/"}
                 and not parsed.query and not parsed.fragment
                 and parsed.port != 0 and not re.search(r"\s|\\", uri))
    except ValueError:
        valid = False
    if not valid:
        raise ConfigError("Invalid NEO4J_URI. Use a Bolt URI such as bolt://localhost:7687 without credentials.")
    return parsed


def read_env(path, *, keys=SETTINGS):
    settings = {}
    if not path.is_file():
        return settings
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise ConfigError("Unable to read the Neo4j environment file as UTF-8.") from None
    for line in lines:
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or key not in keys:
            continue
        if key in settings:
            raise ConfigError(f"Duplicate setting in Neo4j environment file: {key}.")
        value = value.strip()
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise ConfigError(f"Unclosed quoted value for {key}.")
            value = value[1:-1]
        settings[key] = value
    return settings


@dataclass(frozen=True, repr=False)
class Neo4jConfig:
    uri: str
    username: str
    password: str = field(repr=False)
    database: str

    def __post_init__(self):
        values = (self.uri, self.username, self.password, self.database)
        missing = [key for key, value in zip(SETTINGS, values) if not value.strip()]
        if missing:
            raise ConfigError("Missing Neo4j settings: " + ", ".join(missing) + ".")
        validate_uri(self.uri)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", self.database):
            raise ConfigError("Invalid NEO4J_DATABASE. Enter a database name such as neo4j.")

    @property
    def is_local(self):
        parsed = validate_uri(self.uri)
        return parsed.scheme.startswith("bolt") and parsed.hostname in {"localhost", "127.0.0.1", "::1"}


def load_config(env_file=ENV_FILE, environment=None):
    environment = environ if environment is None else environment
    settings = read_env(Path(env_file)) if env_file is not None else {}
    settings.update({key: environment[key] for key in SETTINGS if key in environment})
    return Neo4jConfig(settings.get("NEO4J_URI", "").strip(), settings.get("NEO4J_USERNAME", "").strip(),
                       settings.get("NEO4J_PASSWORD", ""), settings.get("NEO4J_DATABASE", "").strip())
