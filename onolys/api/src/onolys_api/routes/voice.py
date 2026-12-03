"""Practice scenarios, interviews, and the voice relay socket."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, WebSocket
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.utils.constants import InterviewState
from onolys_api.utils.errors import ERROR_RESPONSES, ApiError
from onolys_api.utils.http import ClientInfo, client_info
from onolys_api.utils.ids import ResourceId
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc
from onolys_api.voice.relay import Relay
from onolys_api.voice.service import create_interview, end_interview, public_view

router = APIRouter(prefix="/scenarios", tags=["interviews"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class ScenarioPublic(BaseModel):
    id: str
    title: str
    difficulty: str
    summary: str
    language: str
    voice: str = Field(
        description="The scenario's own voice: the default when `POST /interviews` omits `voice`"
    )


class ScenarioList(BaseModel):
    scenarios: list[ScenarioPublic]
    voices: list[str] = Field(description="Every voice a practice interview may use")


@router.get(
    "", operation_id="listScenarios", response_model=ScenarioList,
    summary="Practice-client scenarios (public fields only)",
)  # fmt: skip
def list_scenarios(request: Request, user: User) -> ScenarioList:
    return ScenarioList(
        scenarios=[ScenarioPublic(**public_view(s)) for s in request.app.state.scenarios.values()],
        voices=request.app.state.voices,
    )


interviews_router = APIRouter(prefix="/interviews", tags=["interviews"], responses=ERROR_RESPONSES)


class CreateInterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(min_length=1, max_length=100)
    voice: str | None = Field(
        None, max_length=64, description="One of the configured voices; default: the scenario's"
    )
    client: ClientInfo | None = Field(None, description="Optional: web build and recorder info")


class EndInterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    discard: bool = Field(False, description="Throw the interview away (state `abandoned`)")
    client: ClientInfo | None = Field(
        None, description="Optional: recorder container and audio engine, added to the interview"
    )


class InterviewLimits(BaseModel):
    max_s: int
    warn_s: int


class InterviewResponse(BaseModel):
    interview_id: str
    state: InterviewState
    voice_url: str = Field(description="`wss://` relay endpoint for this interview")
    scenario: ScenarioPublic
    voice: str
    duration_s: float | None = Field(None, description="Elapsed seconds, as recorded by the relay")
    limits: InterviewLimits


def _view(request: Request, doc: InterviewDoc) -> InterviewResponse:
    settings = request.app.state.settings
    sc = request.app.state.scenarios.get(doc.scenario_id)
    if sc is None:  # scenario removed since the interview was created
        raise ApiError.of(404, "not_found", "Resource not found.")
    return InterviewResponse(
        interview_id=doc.id,
        state=doc.state,
        voice_url=f"{settings.voice_url}/v1/voice/{doc.id}",
        scenario=ScenarioPublic(**public_view(sc)),
        voice=doc.voice,
        duration_s=doc.duration_s,
        limits=InterviewLimits(max_s=settings.ai_max_seconds, warn_s=settings.ai_warn_seconds),
    )


@interviews_router.post(
    "", operation_id="createInterview", status_code=201, response_model=InterviewResponse,
    summary="Start a practice interview (counts one usage unit)",
    description=(
        "Reserves one interview unit first (429 `interview_cap_reached` with `period` when "
        "spent); the unit is given back if the interview ends or is abandoned within "
        "`AI_ABANDON_COUNT_SECONDS` (default 30 seconds). "
        "An earlier unfinished interview is abandoned first."
    ),
)  # fmt: skip
def post_interview(
    request: Request, body: CreateInterviewRequest, user: User
) -> InterviewResponse:
    state = request.app.state
    doc = create_interview(
        state.db, state.settings, state.scenarios, state.voices,
        state.queue, user.uid, body.scenario_id, body.voice,
        client_info(request, body.client), state.clock,
    )
    return _view(request, doc)


@interviews_router.get(
    "/{id}", operation_id="getInterview", response_model=InterviewResponse,
    summary="An interview's state and elapsed time",
)  # fmt: skip
def read_interview(request: Request, id: ResourceId, user: User) -> InterviewResponse:
    return _view(request, interview_docs.get_interview(request.app.state.db, user.uid, id))


@interviews_router.post(
    "/{id}/end", operation_id="endInterview", response_model=InterviewResponse,
    summary="End (or discard) an interview; idempotent",
    description=(
        "`created|live` becomes `ended` (`abandoned` when `discard`). Ending an interview that is "
        "already ended, abandoned or uploaded changes nothing and returns it as it is."
    ),
)  # fmt: skip
def post_end_interview(
    request: Request, id: ResourceId, user: User, body: EndInterviewRequest | None = None
) -> InterviewResponse:
    state = request.app.state
    doc = end_interview(
        state.db, state.settings, user.uid, id, body is not None and body.discard,
        client_info(request, body.client if body is not None else None), state.clock,
    )
    return _view(request, doc)


relay_router = APIRouter()


@relay_router.websocket("/v1/voice/{interview_id}")
async def voice_ws(ws: WebSocket, interview_id: str) -> None:
    await Relay(ws, interview_id).run()
