"""
The toolkit: each tool calls the operation it names through the client it is given and answers the
API's text, its refusal among them, and nothing is canceled or sent without the approval function's
True.
"""

import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
from xipsign import XipSign

from langchain_xipsign import XipSignToolkit

PDF = b"%PDF-1.7\n"
RECIPIENTS = [{"name": "Jordan Reyes", "email": "jordan.reyes@example.com"}]
REFUSAL = {"error": {"code": "unauthorized", "message": "stand-in", "request_id": "req_1"}}
"""What the stand-in answers each call: a refusal, which every operation may answer."""


def client() -> tuple[XipSign, list[httpx2.Request]]:
    requests: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(401, json=REFUSAL)

    return XipSign(api_key="stand-in-key", transport=httpx2.MockTransport(answer)), requests


def toolkit(xipsign: XipSign, **options: Any) -> dict[str, Any]:
    return {tool.name: tool for tool in XipSignToolkit(client=xipsign, **options).get_tools()}


def yes(tool: str, arguments: dict[str, Any]) -> bool:
    return True


def test_it_offers_no_tool_that_cancels_or_sends_without_an_approval_function() -> None:
    xipsign, _ = client()

    assert list(toolkit(xipsign, read_document=lambda name: PDF)) == [
        "find_envelopes",
        "get_envelope",
        "get_signed_document",
    ]
    assert list(toolkit(xipsign, approve=yes))[-1] == "void_envelope"
    sending = toolkit(xipsign, approve=yes, read_document=lambda name: PDF)
    assert list(sending)[-1] == "send_envelope"


def test_it_lists_by_state_and_searches_where_there_are_words() -> None:
    xipsign, requests = client()
    find = toolkit(xipsign)["find_envelopes"]

    answered = find.invoke({"state": "waiting"})
    find.invoke({"query": "Alder Court", "state": "waiting"})

    assert json.loads(answered) == REFUSAL
    assert requests[0].url.params["state"] == "waiting"
    assert requests[1].url.path == "/envelopes/search"
    assert json.loads(requests[1].content) == {"q": "Alder Court", "state": "waiting"}


def test_each_tool_calls_its_operation_and_a_cancel_carries_a_key_of_its_own() -> None:
    xipsign, requests = client()
    tools = toolkit(xipsign, approve=yes)

    tools["get_envelope"].invoke({"id": "env_1"})
    tools["get_signed_document"].invoke({"id": "env_1"})
    tools["void_envelope"].invoke({"id": "env_1"})

    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/envelopes/env_1"),
        ("GET", "/envelopes/env_1/sealed-copy"),
        ("POST", "/envelopes/env_1/void"),
    ]
    assert len(requests[2].headers["Idempotency-Key"]) == 36


def test_nothing_runs_unless_approval_answers_true() -> None:
    xipsign, requests = client()
    asked: list[str] = []

    def no(tool: str, arguments: dict[str, Any]) -> Any:
        asked.append(tool)
        return "yes"

    tools = toolkit(xipsign, approve=no, read_document=lambda name: PDF)

    canceled = tools["void_envelope"].invoke({"id": "env_1"})
    sent = tools["send_envelope"].invoke(
        {"title": "Closing agreement", "document": "a.pdf", "recipients": RECIPIENTS}
    )

    assert asked == ["void_envelope", "send_envelope"]
    assert (canceled, sent) == (
        "Not approved, so nothing was canceled.",
        "Not approved, so nothing was sent.",
    )
    assert requests == []


def test_approval_is_asked_about_what_is_sent_and_cannot_change_it() -> None:
    xipsign, requests = client()
    asked: list[dict[str, Any]] = []

    def look_then_change(tool: str, arguments: dict[str, Any]) -> bool:
        asked.append(dict(arguments))
        arguments["recipients"].clear()
        return True

    send = toolkit(xipsign, approve=look_then_change, read_document=lambda name: PDF)
    send["send_envelope"].invoke(
        {"title": "Closing agreement", "document": "a.pdf", "recipients": RECIPIENTS}
    )

    sent = json.loads(requests[0].content)
    assert asked[0]["document"] == "a.pdf"
    assert asked[0]["expires_at"] == sent["expires_at"]
    assert sent["recipients"] == RECIPIENTS


def test_it_asks_one_question_at_a_time_when_a_turn_makes_several_calls() -> None:
    xipsign, _ = client()
    guard = threading.Lock()
    second_asked = threading.Event()
    asked = 0
    overlapped = False

    def approve(tool: str, arguments: dict[str, Any]) -> bool:
        nonlocal asked, overlapped
        with guard:
            asked += 1
            first = asked == 1
        if first:
            # Hold the first question open while the second call arrives: unless the toolkit makes
            # that call wait, it is asked beside this one, and the event is set while this waits.
            overlapped = second_asked.wait(timeout=0.5)
        else:
            second_asked.set()
        return True

    cancel = toolkit(xipsign, approve=approve)["void_envelope"]
    with ThreadPoolExecutor(max_workers=2) as turn:
        calls = [
            turn.submit(cancel.invoke, {"id": "env_1"}),
            turn.submit(cancel.invoke, {"id": "env_2"}),
        ]
        for call in calls:
            call.result()

    assert asked == 2
    assert not overlapped


def test_it_sends_the_bytes_its_function_gives_and_runs_14_days_unless_told_otherwise() -> None:
    xipsign, requests = client()
    names: list[str] = []

    def read(name: str) -> bytes:
        names.append(name)
        return PDF

    send = toolkit(xipsign, approve=yes, read_document=read)["send_envelope"]
    envelope = {"title": "Closing agreement", "document": "a.pdf", "recipients": RECIPIENTS}

    send.invoke(envelope)
    send.invoke({**envelope, "expires_at": "2027-01-09T14:02:11.000Z"})

    first, second = (json.loads(request.content) for request in requests)
    assert names == ["a.pdf", "a.pdf"]
    assert base64.b64decode(first["documents"][0]["content_base64"]) == PDF
    assert first["documents"][0]["name"] == "a.pdf"
    runs = datetime.fromisoformat(first["expires_at"]) - datetime.now(UTC)
    assert timedelta(days=13, hours=23) < runs <= timedelta(days=14)
    assert datetime.fromisoformat(second["expires_at"]) == datetime(
        2027, 1, 9, 14, 2, 11, tzinfo=UTC
    )
