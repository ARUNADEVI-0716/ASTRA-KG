"""Versioned local REST adapter for the existing ASTRA-KG services."""

from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from knowledge_graph.config import ConfigError
from knowledge_graph.connection import DatabaseError
from retrieval.rag_routing import Context

from . import models as m
from .frontend import DIST, install_frontend
from .security import ApiSecurity
from .services import Services, load_settings, open_services


class ApiProblem(Exception):
    def __init__(self, status, code, message, details=None):
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def error(status, code, message, details=None, *, headers=None):
    body = m.ErrorResponse(error=m.ApiError(code=code, message=message, details=details or {}))
    return JSONResponse(body.model_dump(mode="json"), status_code=status, headers=headers)


def services(request: Request) -> Services:
    return request.app.state.services


def respond(result, *, listing=False):
    if not listing and result.status in {"ambiguous", "not_found", "duplicate_selection"}:
        data = asdict(result)["data"]
        # Intelligence responses wrap the query resolution, while direct queries return it.
        details = data.get("resolution", data)
        status = 404 if result.status == "not_found" else 409
        messages = {"not_found": "No matching record was found.",
                    "ambiguous": "Select one of the matching canonical records.",
                    "duplicate_selection": "Select distinct canonical records."}
        raise ApiProblem(status, result.status, messages[result.status], details)
    return asdict(result)


Service = Annotated[Services, Depends(services)]
Depth = Annotated[int, Query(ge=1, le=3)]
GraphLimit = Annotated[int, Query(ge=1, le=100)]
AuditLimit = Annotated[int, Query(ge=1, le=30)]
IntelligenceLimit = Annotated[int, Query(ge=1, le=20)]
Filters = Annotated[list[m.Term] | None, Query(max_length=10)]
router = APIRouter(prefix="/api/v1", responses={
    400: {"model": m.ErrorResponse}, 404: {"model": m.ErrorResponse}, 409: {"model": m.ErrorResponse},
    422: {"model": m.ErrorResponse}, 500: {"model": m.ErrorResponse}, 503: {"model": m.ErrorResponse},
    504: {"model": m.ErrorResponse},
})


@router.get("/missions/search", response_model=m.Result[m.SearchPage], tags=["missions"])
def search(svc: Service, q: Annotated[m.Term, Query()], mode: m.SearchMode = "partial",
           offset: Annotated[int, Query(ge=0, le=99)] = 0, limit: GraphLimit = 20):
    """Search Mission nodes within a deterministic 100-result ranked window."""
    end = offset + limit
    if end > 100:
        raise ValueError("Search offset plus limit must be at most 100.")
    result = svc.queries.search(q, mode=mode, entity_type="Mission", limit=min(end + 1, 100))
    body = respond(result, listing=True)
    matches = body["data"]["matches"]
    more = len(matches) > end or result.metadata.truncated
    body["data"].update(matches=matches[offset:end], offset=offset, limit=limit,
                        next_offset=end if more and end < 100 else None,
                        window_exhausted=end == 100 and result.metadata.truncated)
    body["metadata"]["truncated"] = body["data"]["window_exhausted"]
    return body


@router.get("/missions/{entity}/profile", response_model=m.Result[m.Profile], tags=["missions"])
def profile(svc: Service, entity: m.Term):
    return respond(svc.queries.profile(entity))


@router.post("/missions/compare", response_model=m.Result[m.Comparison], tags=["missions"])
def compare(svc: Service, selection: m.CompareRequest):
    return respond(svc.queries.compare(selection.entities))


@router.get("/graph/visualization", response_model=m.Result[m.GraphData], tags=["graph"])
@router.get("/graph/neighbors", response_model=m.Result[m.GraphData], tags=["graph"])
def neighbors(svc: Service, entity: Annotated[m.Term, Query()], depth: Depth = 1, limit: GraphLimit = 20,
              direction: m.Direction = "both", relationship_types: Filters = None, node_labels: Filters = None):
    """Return graph nodes and factual edges for a bounded view."""
    return respond(svc.queries.neighbours(entity, depth=depth, limit=limit, direction=direction,
                                          relationship_types=relationship_types or (), node_labels=node_labels or ()))


@router.post("/graph/paths", response_model=m.Result[m.PathData], tags=["graph"])
def paths(svc: Service, path: m.PathRequest):
    return respond(svc.queries.path(**path.model_dump()))


@router.get("/intelligence/patterns", response_model=m.Result[m.PatternData], tags=["intelligence"])
def patterns(svc: Service, subsystem: Annotated[m.Term | None, Query()] = None):
    return respond(svc.patterns.discover(subsystem=subsystem))


@router.get("/intelligence/advisor", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def advisor(svc: Service, entity: Annotated[m.Term, Query()], limit: IntelligenceLimit = 8):
    return respond(svc.intelligence.advise(entity, limit=limit))


@router.get("/intelligence/checklist", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def checklist(svc: Service, entity: Annotated[m.Term, Query()], limit: IntelligenceLimit = 8):
    return respond(svc.intelligence.checklist(entity, limit=limit))


@router.get("/intelligence/temporal", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def temporal(svc: Service, entity: Annotated[m.Term, Query()]):
    return respond(svc.intelligence.temporal(entity))


@router.post("/intelligence/technology", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def technology(svc: Service, selection: m.CompareRequest):
    return respond(svc.intelligence.technology(selection.entities))


@router.get("/intelligence/impact", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def impact(svc: Service, subsystem: Annotated[m.Term, Query()], scenario: m.Scenario = "degradation"):
    return respond(svc.intelligence.impact(subsystem, scenario=scenario))


@router.get("/intelligence/uncertainty", response_model=m.Result[m.IntelligenceData], tags=["intelligence"])
def uncertainty(svc: Service, identifier: Annotated[m.Term, Query()], kind: m.EvidenceKind = "node"):
    return respond(svc.intelligence.uncertainty(identifier, kind=kind))


@router.post("/chat", response_model=m.ChatResponse, tags=["assistant"])
def chat(svc: Service, message: m.ChatRequest):
    context = Context(**message.context.model_dump()) if message.context else None
    return asdict(svc.assistant.answer(message.question, context))


@router.get("/evidence/{identifier}", response_model=m.Result[m.EvidenceData], tags=["evidence"])
def evidence(svc: Service, identifier: m.Term, kind: m.EvidenceKind = "node", limit: AuditLimit = 20):
    return respond(svc.queries.evidence(identifier, kind=kind, limit=limit))


@router.get("/provenance/{identifier}", response_model=m.Result[m.ProvenanceData], tags=["evidence"])
def provenance(svc: Service, identifier: m.Term, kind: m.EvidenceKind = "node", limit: AuditLimit = 20):
    return respond(svc.queries.provenance(identifier, kind=kind, limit=limit))


@router.get("/conflicts/{identifier}", response_model=m.Result[m.ConflictData], tags=["evidence"])
def conflicts(svc: Service, identifier: m.Term, kind: m.EvidenceKind = "node", limit: AuditLimit = 20):
    return respond(svc.queries.conflicts(identifier, kind=kind, limit=limit))


@router.get("/dashboard/stats", response_model=m.Result[m.Dashboard], tags=["system"])
def dashboard(svc: Service):
    return respond(svc.queries.dashboard())


@router.get("/health/live", response_model=m.Health, response_model_exclude_none=True, tags=["system"])
def live():
    return {"status": "alive"}


@router.get("/health/ready", response_model=m.Health, tags=["system"])
def ready(svc: Service):
    return svc.ready()


def create_app(settings=None, *, service_context=open_services, frontend_dir=DIST):
    settings = settings if settings is not None else load_settings()

    @asynccontextmanager
    async def lifespan(application):
        with service_context(settings) as active:
            application.state.services = active
            try:
                yield
            finally:
                del application.state.services

    app = FastAPI(title="ASTRA-KG API", version="1.0.0", lifespan=lifespan,
                  openapi_url=None if settings.production else "/openapi.json",
                  docs_url=None if settings.production else "/docs",
                  redoc_url=None if settings.production else "/redoc",
                  description="Read-only mission intelligence, provenance and evidence-grounded assistance.")
    app.include_router(router)
    if settings.serve_frontend:
        install_frontend(app, frontend_dir)
    app.add_middleware(ApiSecurity, token=settings.token, requests_per_minute=settings.request_limit,
                       chat_per_minute=settings.chat_limit, serve_frontend=settings.serve_frontend,
                       public_demo=settings.public_demo)
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization"])
    if settings.hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.hosts), www_redirect=False)

    @app.exception_handler(ApiProblem)
    async def known_problem(request, exc):
        return error(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        issues = [{"location": list(issue["loc"]), "type": issue["type"]} for issue in exc.errors()]
        return error(422, "validation_error", "Request validation failed.", {"issues": issues})

    @app.exception_handler(ValueError)
    async def invalid_argument(request, exc):
        return error(400, "invalid_argument", str(exc))

    @app.exception_handler(HTTPException)
    async def framework_error(request, exc):
        messages = {404: "Route not found.", 405: "Method not allowed."}
        return error(exc.status_code, "http_error", messages.get(exc.status_code, "HTTP request failed."),
                     headers=exc.headers)

    @app.exception_handler(DatabaseError)
    async def database_error(request, exc):
        timed_out = exc.category == "timeout"
        return error(504 if timed_out else 503, "database_timeout" if timed_out else "database_unavailable",
                     "The database query timed out." if timed_out else "The graph database is unavailable.")

    @app.exception_handler(ConfigError)
    async def configuration_error(request, exc):
        return error(503, "service_unavailable", "The service configuration is unavailable.")

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        return error(500, "internal_error", "The server could not complete the request.")

    return app
