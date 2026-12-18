"""
XipSign's tools for LangChain. Each calls XipSign's API through the `XipSign` client you give, and
answers the text the API answered, its refusal among them. Canceling and sending run only where your
`approve` function answers True.
"""

import base64
import copy
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any, Literal

from langchain_core.tools import BaseTool, BaseToolkit, StructuredTool
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr
from xipsign import XipSign
from xipsign.models import (
    CreateEnvelope,
    ListEnvelopesState,
    SearchEnvelopes,
)

from .config import EXPIRY_DAYS

State = Literal["waiting", "completed", "declined", "expired", "canceled"]

Approve = Callable[[str, dict[str, Any]], bool]
"""Whether a call of the tool of this name, with these arguments, may run."""

ReadDocument = Callable[[str], bytes]
"""The bytes of a document, by the name the model gave it."""


class FindEnvelopes(BaseModel):
    """What find_envelopes takes."""

    query: str | None = Field(
        None,
        max_length=200,
        description="Words in the envelope's title, or in a recipient's name or email address.",
    )
    state: State | None = Field(None, description="Only envelopes in this state.")
    limit: int | None = Field(None, ge=1, le=100, description="How many envelopes to list.")
    starting_after: str | None = Field(
        None, description="The next_cursor of the page before, to list the page after it."
    )


class OneEnvelope(BaseModel):
    """What a tool that acts on one envelope takes."""

    id: str = Field(description="The envelope's id.")


class Recipient(BaseModel):
    """One person an envelope goes to."""

    name: str = Field(max_length=200)
    email: str
    role: Literal["signer", "copy"] | None = None


class SendEnvelope(BaseModel):
    """What send_envelope takes."""

    title: str = Field(max_length=200, description="The envelope's title.")
    document: str = Field(description="The PDF to send, by its name.")
    recipients: list[Recipient] = Field(
        min_length=1,
        max_length=10,
        description=(
            "The people, in order: each one's name, email address and role, signer or copy. "
            "At least one signs."
        ),
    )
    routing: Literal["in_order", "at_once"] | None = Field(
        None, description="Whether each signs in turn, the default, or all at once."
    )
    expires_at: str | None = Field(
        None,
        description="When the envelope expires, as 2027-01-15T23:59:59Z, at most 365 days away.",
    )


class XipSignToolkit(BaseToolkit):
    """
    The tools that find and read envelopes and give a signed copy, the tool that cancels one where
    you give `approve`, and the tool that sends one where you also give `read_document`.

    ```python
    xipsign = XipSign(api_key=os.environ["XIPSIGN_KEY"])
    tools = XipSignToolkit(client=xipsign).get_tools()
    ```
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    client: XipSign
    """The client every tool calls the API through."""

    approve: Approve | None = None
    """Asked before each call that cancels or sends; without it neither tool is offered."""

    read_document: ReadDocument | None = None
    """Gives the PDF to send, so a model reads no file you haven't handed it."""

    expiry_days: int = EXPIRY_DAYS
    """How many days an envelope runs where the model names no expiry."""

    _asking: Lock = PrivateAttr(default_factory=Lock)

    def get_tools(self) -> list[BaseTool]:
        tools: list[BaseTool] = [
            StructuredTool.from_function(
                func=self._find,
                name="find_envelopes",
                description=(
                    "Lists your XipSign organization's envelopes, newest first, a page at a time, "
                    "each with its id, title, status and recipients. Use it to find an envelope by "
                    "words in its title or in a recipient's name or email address, or to list the "
                    "envelopes in one state."
                ),
                args_schema=FindEnvelopes,
            ),
            StructuredTool.from_function(
                func=self._get,
                name="get_envelope",
                description=(
                    "Reads one envelope of your XipSign organization, by its id: its status, its "
                    "document and where each recipient stands."
                ),
                args_schema=OneEnvelope,
            ),
            StructuredTool.from_function(
                func=self._signed,
                name="get_signed_document",
                description=(
                    "Gives a link to download a completed envelope's signed document, sealed, with "
                    "its certificate of completion as its last pages, and the link's expiry and "
                    "the file's size and SHA-256."
                ),
                args_schema=OneEnvelope,
            ),
        ]
        if self.approve is None:
            return tools
        tools.append(
            StructuredTool.from_function(
                func=self._void,
                name="void_envelope",
                description=(
                    "Cancels an envelope that is out for signature, which voids it: no recipient "
                    "can open or sign it after, and no reminder goes out. It cannot be undone."
                ),
                args_schema=OneEnvelope,
            )
        )
        if self.read_document is None:
            return tools
        tools.append(
            StructuredTool.from_function(
                func=self._send,
                name="send_envelope",
                description=(
                    "Sends a PDF for signature: XipSign emails the people named, each a signer "
                    "or a person who gets a copy, in the order given, or all at once. Without "
                    f"expires_at, the envelope runs {self.expiry_days} days."
                ),
                args_schema=SendEnvelope,
            )
        )
        return tools

    def _find(self, **arguments: Any) -> str:
        page = FindEnvelopes.model_validate(arguments).model_dump(exclude_none=True)
        query = page.pop("query", None)
        if query is None:
            if "state" in page:
                page["state"] = ListEnvelopesState(page["state"])
            return _text(self.client.list_envelopes(**page).content)
        body = SearchEnvelopes.from_dict({"q": query, **page})
        return _text(self.client.search_envelopes(body=body).content)

    def _get(self, **arguments: Any) -> str:
        return _text(self.client.get_envelope(OneEnvelope.model_validate(arguments).id).content)

    def _signed(self, **arguments: Any) -> str:
        return _text(self.client.get_sealed_copy(OneEnvelope.model_validate(arguments).id).content)

    def _void(self, **arguments: Any) -> str:
        envelope = OneEnvelope.model_validate(arguments)
        if not self._allowed("void_envelope", envelope.model_dump()):
            return "Not approved, so nothing was canceled."
        response = self.client.void_envelope(envelope.id, idempotency_key=str(uuid.uuid4()))
        return _text(response.content)

    def _send(self, **arguments: Any) -> str:
        given = SendEnvelope.model_validate(arguments).model_dump(exclude_none=True)
        # Set before the asking, so what is approved names the day the envelope expires.
        given.setdefault(
            "expires_at",
            (datetime.now(UTC) + timedelta(days=self.expiry_days)).isoformat(),
        )
        if not self._allowed("send_envelope", given):
            return "Not approved, so nothing was sent."
        assert self.read_document is not None
        name = given.pop("document")
        document = {
            "name": name,
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(self.read_document(name)).decode(),
        }
        response = self.client.create_envelope(
            idempotency_key=str(uuid.uuid4()),
            body=CreateEnvelope.from_dict({**given, "documents": [document]}),
        )
        return _text(response.content)

    def _allowed(self, tool: str, arguments: dict[str, Any]) -> bool:
        # Only True is a yes: an approval function that returns nothing approves nothing.
        # A copy, so that what is sent is what was asked about, whatever the function does with it.
        if self.approve is None:
            return False
        # One question at a time: the calls a model makes in one turn run on threads together, and
        # two questions at once would share one keyboard, so an answer could go to the wrong call.
        with self._asking:
            return self.approve(tool, copy.deepcopy(arguments)) is True


def _text(content: bytes) -> str:
    """What the API answered, as it answered it."""
    return content.decode()
