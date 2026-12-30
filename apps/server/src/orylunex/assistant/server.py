"""The MCP side: one protocol adapter over AgentGateway, and the stdio
transport. assistant/http.py is the other transport.

The low-level server of the SDK is used on purpose: the decorators of `MCPServer` drop unknown arguments and turn "1"
into 1, while the app refuses both."""

import base64
import logging
import sys
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

import anyio
import anyio.to_thread
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError
from mcp_types import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ContentBlock,
    DiscoverResult,
    GetPromptRequestParams,
    GetPromptResult,
    ImageContent,
    ListPromptsResult,
    ListToolsResult,
    PaginatedRequestParams,
    Prompt,
    PromptArgument,
    PromptMessage,
    TextContent,
    Tool,
    ToolAnnotations,
)

from orylunex.assistant.errors import GENERIC, FinalError, ToolError
from orylunex.assistant.gateway import AgentGateway, AgentSession, Credentials
from orylunex.assistant.presence import PresenceNotes
from orylunex.assistant.prompts import Prompt as OwnPrompt
from orylunex.assistant.prompts import PromptError
from orylunex.assistant.toolbox import Tool as OwnTool

log = logging.getLogger(__name__)

# The session of the request being answered: set by serve_stdio once, by the HTTP adapter for each request. The
# handlers of a stateless HTTP request get no headers from the SDK, so this is how they find the agent.
current_session: ContextVar[AgentSession] = ContextVar("current_session")

RESULT_CHARACTERS = 200_000
"""How long an answer Claude Code hands to the model as it is. A longer one it saves to a file, and the sessions of
`orylunex orbit` may not read there. Without this it is 50,000: a Brief alone, or a description with a long comment, is
more."""

Resolve = Callable[[], Awaitable[AgentSession]]


def describe(tool: OwnTool[Any]) -> Tool:
    return Tool(
        name=tool.name,
        description=tool.description,
        input_schema=tool.input.model_json_schema(),
        annotations=ToolAnnotations(
            read_only_hint=not tool.writes,
            destructive_hint=tool.destructive if tool.writes else None,
            idempotent_hint=False if tool.writes else None,
            open_world_hint=False,
        ),
        _meta={"anthropic/maxResultSizeChars": RESULT_CHARACTERS},
    )


def describe_prompt(prompt: OwnPrompt) -> Prompt:
    return Prompt(
        name=prompt.name,
        title=prompt.title,
        description=prompt.description,
        arguments=[
            PromptArgument(name=a.name, description=a.description, required=a.required) for a in prompt.arguments
        ],
    )


class OrylunexServer(Server[Any]):
    """Every request finds its agent through `resolve`, which authenticates it and reads its memberships again. Each
    call into the core runs in a worker thread, under one limiter for the process: SQLite blocks, and the connection
    is used by one thread at a time."""

    def __init__(
        self,
        resolve: Resolve,
        limiter: anyio.CapacityLimiter,
        after_tool: Callable[[AgentSession], None] | None = None,
    ):
        """`after_tool`: told of each tool call as it ends, refused or not; it must return at once (stdio's presence:
        over HTTP, Authenticate notes it once the answer is sent)."""
        self._resolve = resolve
        self._limiter = limiter
        self._after_tool = after_tool
        super().__init__(
            "orylunex",
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool,
            on_list_prompts=self._list_prompts,
            on_get_prompt=self._get_prompt,
        )

    def create_initialization_options(
        self,
        notification_options: NotificationOptions | None = None,
        experimental_capabilities: dict[str, dict[str, Any]] | None = None,
        extensions: dict[str, dict[str, Any]] | None = None,
    ) -> InitializationOptions:
        """Answered at `initialize`, with the instructions for the agent's roles now (writing or read-only)."""
        self.instructions = current_session.get().instructions
        return super().create_initialization_options(notification_options, experimental_capabilities, extensions)

    async def _handle_discover(self, ctx: Any, params: Any) -> DiscoverResult:
        """`server/discover`, which newer clients send instead of `initialize`: the SDK answers it with the instructions
        of the server, which are those of the last `initialize`, maybe of another agent. These are the caller's."""
        session = await self._session()
        found = await super()._handle_discover(ctx, params)
        return found.model_copy(update={"instructions": session.instructions})

    async def _session(self) -> AgentSession:
        """The agent's session for this request; an MCPError when it cannot be made (the text says no more)."""
        try:
            return await self._resolve()
        except ToolError as exc:
            raise MCPError(INTERNAL_ERROR, str(exc)) from None

    async def _list_tools(self, _ctx: Any, _params: PaginatedRequestParams | None) -> ListToolsResult:
        session = await self._session()
        return ListToolsResult(tools=[describe(tool) for tool in session.tools()])

    async def _call_tool(self, _ctx: Any, params: CallToolRequestParams) -> CallToolResult:
        session = None
        try:
            session = await self._resolve()
            session.tool_called = True
            # A transaction never spans an await.
            answer = await anyio.to_thread.run_sync(
                session.answer, params.name, params.arguments or {}, limiter=self._limiter
            )
        except ToolError as exc:
            return CallToolResult(content=[TextContent(text=str(exc))], is_error=True)
        finally:
            if session is not None and self._after_tool is not None:
                self._after_tool(session)
        content: list[ContentBlock] = [TextContent(text=answer.text)]
        if answer.image is not None:
            data = base64.b64encode(answer.image.content).decode()
            content.append(ImageContent(data=data, mime_type=answer.image.content_type))
        return CallToolResult(content=content)

    async def _list_prompts(self, _ctx: Any, _params: PaginatedRequestParams | None) -> ListPromptsResult:
        session = await self._session()
        return ListPromptsResult(prompts=[describe_prompt(prompt) for prompt in session.prompts()])

    async def _get_prompt(self, _ctx: Any, params: GetPromptRequestParams) -> GetPromptResult:
        session = await self._session()
        prompt = next((p for p in session.prompts() if p.name == params.name), None)
        try:
            if prompt is None:
                raise PromptError(f"There is no request named {params.name}")
            # In the worker thread: `work_cycle` asks `has_work`, on SQLite.
            text = await anyio.to_thread.run_sync(prompt.message, params.arguments or {}, limiter=self._limiter)
        except PromptError as exc:
            raise MCPError(INVALID_PARAMS, str(exc)) from None
        except ToolError as exc:
            raise MCPError(INTERNAL_ERROR, str(exc)) from None
        message = PromptMessage(role="user", content=TextContent(text=text))
        return GetPromptResult(description=prompt.description, messages=[message])


def later_session(gateway: AgentGateway, credentials: Credentials) -> AgentSession:
    """A session after the first one: a refusal now (the agent disabled, a new token) reads as the generic error, as
    its reason is the people's to see in Orylunex."""
    try:
        return gateway.session(credentials)
    except ToolError:
        raise
    except Exception as exc:
        log.warning("the agent's session was refused: %s", type(exc).__name__)
        raise FinalError(GENERIC) from None


def serve_stdio(gateway: AgentGateway, credentials: Credentials, first: AgentSession) -> None:
    """Answer the assistant that started this process until it closes the connection. `first` is the session that
    cli.py made before starting, which refuses to start when it cannot. Standard output belongs to the protocol; the
    log goes to standard error, warnings and above."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    limiter = anyio.CapacityLimiter(1)

    async def resolve() -> AgentSession:
        return await anyio.to_thread.run_sync(later_session, gateway, credentials, limiter=limiter)

    presence = PresenceNotes()

    async def note(session: AgentSession) -> None:
        await anyio.to_thread.run_sync(lambda: presence.safe_note(session, tool=True), limiter=limiter)

    async def run() -> None:
        current_session.set(first)  # the instructions of `initialize`
        async with anyio.create_task_group() as notes:  # apart from the calls: no answer waits for a note

            def after_tool(session: AgentSession) -> None:
                notes.start_soon(note, session)

            server = OrylunexServer(resolve, limiter, after_tool)
            async with stdio_server() as (read_stream, write_stream):
                await server.run(read_stream, write_stream, server.create_initialization_options())

    anyio.run(run)
