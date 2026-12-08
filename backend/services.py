"""Server-only API configuration and Neo4j connection lifecycle."""

from contextlib import contextmanager
from dataclasses import dataclass
from os import environ
from pathlib import Path
from urllib.parse import urlsplit

from knowledge_graph.config import ConfigError, ENV_FILE, read_env
from knowledge_graph.connection import Neo4jConnection
from knowledge_graph.health_check import check_connection
from knowledge_graph.query_service import QueryService
from knowledge_graph.schema_manager import local_config
from pipeline.intelligence.failure_patterns import FailurePatternService
from pipeline.intelligence.mission_intelligence import MissionIntelligence
from retrieval.gemini_provider import gemini_from_env
from retrieval.graph_rag import GraphRAGAssistant


KEYS = ("ASTRA_API_CORS_ORIGINS", "ASTRA_API_QUERY_TIMEOUT", "ASTRA_API_ENABLE_GEMINI")


@dataclass(frozen=True)
class Settings:
    env_file: Path = ENV_FILE
    cors_origins: tuple[str, ...] = ()
    query_timeout: int = 5
    enable_gemini: bool = False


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
    return Settings(Path(env_file), origins, timeout, enable == "true")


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
    with Neo4jConnection(local_config(settings.env_file)) as connection:
        queries = QueryService(connection, timeout=settings.query_timeout)
        intelligence = MissionIntelligence(queries)
        yield Services(queries, intelligence, intelligence.failures,
                       GraphRAGAssistant(queries, provider=provider), connection)
