"""Server-only API configuration and Neo4j connection lifecycle."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from os import environ
from pathlib import Path
import re
from urllib.parse import urlsplit

from knowledge_graph.config import ConfigError, ENV_FILE, load_config, read_env
from knowledge_graph.connection import Neo4jConnection
from knowledge_graph.health_check import check_connection
from knowledge_graph.query_service import QueryService
from knowledge_graph.schema_manager import local_config
from pipeline.intelligence.failure_patterns import FailurePatternService
from pipeline.intelligence.mission_intelligence import MissionIntelligence
from retrieval.gemini_provider import gemini_from_env
from retrieval.graph_rag import GraphRAGAssistant


KEYS = ("ASTRA_API_CORS_ORIGINS", "ASTRA_API_QUERY_TIMEOUT", "ASTRA_API_ENABLE_GEMINI",
        "ASTRA_API_MODE", "ASTRA_API_ACCESS_TOKEN", "ASTRA_API_ALLOWED_HOSTS",
        "ASTRA_API_REQUESTS_PER_MINUTE", "ASTRA_API_CHAT_PER_MINUTE", "ASTRA_API_SERVE_FRONTEND")


@dataclass(frozen=True)
class Settings:
    env_file: Path = ENV_FILE
    cors_origins: tuple[str, ...] = ()
    query_timeout: int = 5
    enable_gemini: bool = False
    production: bool = False
    token: str = field(default="", repr=False)
    hosts: tuple[str, ...] = ()
    request_limit: int = 120
    chat_limit: int = 8
    serve_frontend: bool = False
    public_demo: bool = False

    def __post_init__(self):
        if self.public_demo and (not self.production or not self.serve_frontend or self.token
                                 or self.enable_gemini or self.cors_origins):
            raise ConfigError("Public demo requires hosted frontend serving, empty CORS, and no token or Gemini.")
        if self.production and (not self.hosts or (not self.public_demo and not self.token)):
            raise ConfigError("Hosted mode requires an API host allowlist. Private production also requires a token.")
        if self.token and not re.fullmatch(r"[A-Za-z0-9_-]{32,200}", self.token):
            raise ConfigError("Use a random URL-safe access token of 32 to 200 characters.")
        if self.production and any(not origin.startswith("https://") for origin in self.cors_origins):
            raise ConfigError("Production cross-origin access requires HTTPS origins.")
        if any(not re.fullmatch(r"[A-Za-z0-9.-]+", host) for host in self.hosts):
            raise ConfigError("API allowed hosts must be exact hostnames.")
        if not 1 <= self.chat_limit <= self.request_limit <= 2000:
            raise ConfigError("Rate limits must be positive and the chat limit cannot exceed the general limit.")


def load_settings(env_file=ENV_FILE, environment=None):
    environment = environ if environment is None else environment
    settings = read_env(Path(env_file), keys=KEYS)
    settings.update({key: environment[key] for key in KEYS if key in environment})
    origins = tuple(dict.fromkeys(part.strip() for part in settings.get(KEYS[0], "").split(",") if part.strip()))
    for value in origins:
        try:
            origin = urlsplit(value)
            valid = (origin.scheme in {"http", "https"} and origin.hostname
                     and origin.username is None and origin.password is None and origin.port != 0
                     and not any((origin.path, origin.query, origin.fragment))
                     and not any(c.isspace() or c in "*\\" for c in value))
        except ValueError:
            valid = False
        if not valid:
            raise ConfigError("CORS entries must be exact HTTP(S) origins without paths or wildcards.")
    try:
        timeout = int(settings.get(KEYS[1], "5"))
    except ValueError:
        timeout = 0
    if not 1 <= timeout <= 30:
        raise ConfigError("ASTRA_API_QUERY_TIMEOUT must be between 1 and 30 seconds.")
    enable = settings.get(KEYS[2], "false").casefold()
    if enable not in {"true", "false"}:
        raise ConfigError("ASTRA_API_ENABLE_GEMINI must be true or false.")
    mode = settings.get(KEYS[3], "local")
    if mode not in {"local", "production", "public-demo"}:
        raise ConfigError("ASTRA_API_MODE must be local, production or public-demo.")
    hosts = tuple(part.strip().lower() for part in settings.get(KEYS[5], "").split(",") if part.strip())
    try:
        limits = (int(settings.get(KEYS[6], "120")), int(settings.get(KEYS[7], "8")))
    except ValueError:
        raise ConfigError("API rate limits must be integers.") from None
    serve_frontend = settings.get(KEYS[8], "false").casefold()
    if serve_frontend not in {"true", "false"}:
        raise ConfigError("ASTRA_API_SERVE_FRONTEND must be true or false.")
    return Settings(Path(env_file), origins, timeout, enable == "true", mode != "local",
                    settings.get(KEYS[4], ""), hosts, *limits, serve_frontend == "true",
                    public_demo=mode == "public-demo")


@dataclass
class Services:
    queries: QueryService
    intelligence: MissionIntelligence
    patterns: FailurePatternService
    assistant: GraphRAGAssistant
    connection: Neo4jConnection

    def ready(self):
        details = check_connection(self.connection)
        return {"status": "ready", "database_version": details["server_version"]}


@contextmanager
def open_services(settings):
    provider = None
    if settings.enable_gemini:
        try:
            provider = gemini_from_env(settings.env_file)
        except ConfigError:
            # Local answers remain available if the optional provider is misconfigured.
            pass
    config = load_config(settings.env_file) if settings.production else local_config(settings.env_file)
    if settings.production and not (config.uri.startswith(("bolt+s://", "neo4j+s://")) or config.is_local):
        raise ConfigError("Remote production Neo4j requires verified TLS with neo4j+s or bolt+s.")
    with Neo4jConnection(config) as connection:
        queries = QueryService(connection, timeout=settings.query_timeout)
        intelligence = MissionIntelligence(queries)
        yield Services(queries, intelligence, intelligence.failures,
                       GraphRAGAssistant(queries, provider=provider), connection)
