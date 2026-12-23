#!/usr/bin/env python3
"""Offline test suite for scripts/instagram_profiles.py (stdlib unittest only).

Uses a local fake Datapal MCP server with renamed endpoints and options to
prove the script discovers everything at runtime. No network is needed.

Run: python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import instagram_profiles  # noqa: E402

SECRET = "test-secret-key-123"
PLATFORM = "instagram"
TRUNCATION_MARKER = (
    "\n\n[truncated: 900 more characters. Narrow the request: fewer inputs, "
    "fewer pages, or start with list_endpoints.]"
)

ENDPOINTS: List[Dict[str, Any]] = [
    {
        "id": "instagram.accounts.details",
        "description": "Get details about an Instagram profile",
        "input": "username",
        "input_desc": "Instagram username (with or without @) or profile link",
        "options": [],
    },
    {
        "id": "instagram.accounts.feed",
        "description": "List posts from a Instagram profile",
        "input": "username",
        "input_desc": "Instagram username (with or without @) or profile link",
        "options": [
            {
                "name": "order",
                "type": "string",
                "choices": ["newest", "oldest"],
                "desc": "Which order to fetch",
            },
            {"name": "pages", "type": "integer", "desc": "Pages to fetch"},
            {"name": "hd", "type": "boolean", "desc": "Only HD posts"},
        ],
    },
    {
        "id": "instagram.accounts.clips",
        "description": "List reels from a Instagram profile",
        "input": "username",
        "input_desc": "Instagram username (with or without @) or profile link",
        "options": [{"name": "pages", "type": "integer", "desc": "Pages to fetch"}],
    },
    {
        "id": "instagram.posts.details",
        "description": "Get details about an Instagram post",
        "input": "post",
        "input_desc": "Instagram post link or post shortcode",
        "options": [],
    },
    {
        "id": "instagram.reels.details",
        "description": "Get details about an Instagram reel",
        "input": "reel",
        "input_desc": "Instagram reel link or reel shortcode",
        "options": [],
    },
    {
        "id": "instagram.tags.clips",
        "description": "List reels from an Instagram hashtag",
        "input": "hashtag",
        "input_desc": "Hashtag, with or without the #",
        "options": [{"name": "pages", "type": "integer", "desc": "Pages to fetch"}],
    },
    {
        "id": "instagram.discover.accounts",
        "description": "Find Instagram profiles by keywords",
        "input": "keywords",
        "input_desc": "Words or query to search for",
        "options": [{"name": "pages", "type": "integer", "desc": "Pages to fetch"}],
    },
    {
        "id": "instagram.discover.clips",
        "description": "Find popular Instagram reels by keywords",
        "input": "keywords",
        "input_desc": "Keywords describing the topic",
        "options": [{"name": "pages", "type": "integer", "desc": "Pages to fetch"}],
    },
]

MODE_ENDPOINTS = {
    "info": "instagram.accounts.details",
    "posts": "instagram.accounts.feed",
    "reels": "instagram.accounts.clips",
    "search": "instagram.discover.accounts",
}
MODE_INPUTS = {
    "info": ["@creator"],
    "posts": ["@creator"],
    "reels": ["@creator"],
    "search": ["coffee roasters"],
}
DEFAULT_MODE = "info"
EXPECTED_MODES_LINE = "Valid modes: info, posts, reels, search"

# The endpoint used for the scrape test has options, so that test selects the
# posts mode explicitly. The default mode is info, which accepts no options.
SCRAPE_MODE: Optional[str] = "posts"
SCRAPE_ENDPOINT = "instagram.accounts.feed"
OPTION_ARGS = [
    "--option",
    "order=newest",
    "--option",
    "pages=2",
    "--option",
    "hd=1",
]
EXPECTED_OPTIONS = {"order": "newest", "pages": 2, "hd": True}
OPTION_ERROR_CASES: List[Tuple[List[str], str]] = [
    (
        ["--mode", "posts", "@creator", "--option", "nope=1"],
        "Available options from the catalog: order, pages, hd",
    ),
    (
        ["--mode", "posts", "@creator", "--option", "order=weird"],
        "newest, oldest",
    ),
    (
        ["--mode", "posts", "@creator", "--option", "pages=1.5"],
        "must be an integer",
    ),
    (
        ["--mode", "posts", "@creator", "--option", "hd=maybe"],
        "must be true or false",
    ),
    (
        [
            "--mode",
            "posts",
            "@creator",
            "--option",
            "pages=1",
            "--option",
            "pages=2",
        ],
        "more than once",
    ),
    (
        ["--mode", "posts", "@creator", "--option", "order"],
        "expected NAME=VALUE",
    ),
    (["@creator", "--option", "pages=1"], "does not accept any options"),
]

OVERRIDE_ENDPOINT_ARG = "/v1/instagram/accounts/feed"
OVERRIDE_OPTION_ARGS = ["--option", "order=newest"]
EXPECTED_OVERRIDE_OPTIONS = {"order": "newest"}
DESCRIBE_TARGET = "instagram.accounts.feed"
DESCRIBE_SNIPPET = "one of: newest, oldest"

TIED_ENDPOINTS: List[Dict[str, Any]] = [
    {
        "id": "instagram.one.details",
        "description": "Get details about an Instagram profile",
        "input": "username",
        "input_desc": "username",
        "options": [],
    },
    {
        "id": "instagram.two.details",
        "description": "Get details about an Instagram profile",
        "input": "username",
        "input_desc": "username",
        "options": [],
    },
]
TIED_IDS = ("instagram.one.details", "instagram.two.details")

def render_catalog(endpoints: List[Dict[str, Any]]) -> str:
    lines = [f"## {PLATFORM}"]
    for ep in endpoints:
        labels: List[str] = []
        for opt in ep["options"]:
            if opt["type"] == "integer":
                labels.append(f"{opt['name']} (integer)")
            elif opt["type"] == "boolean":
                labels.append(f"{opt['name']} (true|false)")
            elif opt.get("choices"):
                labels.append(f"{opt['name']}=" + "|".join(opt["choices"]))
            else:
                labels.append(f"{opt['name']} (string)")
        options = ", ".join(labels) if labels else "none"
        lines.append(
            f"- {ep['id']} — {ep['description']} | input: {ep['input']} "
            f"({ep['input_desc']}) | options: {options}"
        )
    return "\n".join(lines)


def render_describe(ep: Dict[str, Any]) -> str:
    lines = [
        f"{ep['id']} — {ep['description']}",
        "REST: GET /v1/fake/path?input=<value> for one result; POST is not used by this test.",
        f"input: {ep['input']} — {ep['input_desc']}",
        "options:",
    ]
    if not ep["options"]:
        lines.append("- none (this endpoint takes no extra options)")
    else:
        for opt in ep["options"]:
            parts = [opt["type"]]
            if opt.get("choices"):
                parts.append("one of: " + ", ".join(opt["choices"]))
                if opt.get("nullable"):
                    parts.append("omit for no filter")
            lines.append(
                f"- {opt['name']} ({'; '.join(parts)}) — {opt.get('desc', '')}"
            )
    lines.extend(
        [
            "credits: 1 credit per page fetched per input (pages defaults to 1).",
            "response: single input returns ItemResult; multiple inputs return BatchResponse. "
            "If a batch is still queued/running, poll it with get_batch.",
        ]
    )
    return "\n".join(lines)


def normalize_endpoint(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        return ""
    without = re.sub(r"^https?://[^/]+", "", trimmed, flags=re.I).strip("/")
    if without.lower().startswith("v1/"):
        without = without[3:]
    return without.strip("/").replace("/", ".").lower()


def single_result_text(input_value: str, data: Any) -> str:
    return json.dumps(
        {
            "input": {"value": input_value},
            "status": "ok",
            "data": data,
            "meta": {"latency_ms": 10, "credits_charged": 1},
        },
        indent=2,
    )


def batch_text(
    batch_id: str,
    status: str,
    *,
    total: int = 2,
    done: Optional[int] = None,
    ok: Optional[int] = None,
    failed: int = 0,
    items: Optional[List[Dict[str, Any]]] = None,
) -> str:
    if done is None:
        done = total if status in ("completed", "failed") else 0
    if ok is None:
        ok = max(0, done - failed)
    return json.dumps(
        {
            "batch_id": batch_id,
            "endpoint": "/v1/fake/path",
            "status": status,
            "summary": {
                "total": total,
                "done": done,
                "ok": ok,
                "failed": failed,
                "credits_charged": ok,
            },
            "items": items if items is not None else [],
        },
        indent=2,
    )


def default_scrape_handler(args: Dict[str, Any], auth: Optional[str]) -> Tuple[str, bool]:
    inputs = args.get("inputs") or []
    if len(inputs) == 1:
        return (
            single_result_text(
                inputs[0],
                {
                    "videos": [
                        {
                            "id": "v1",
                            "input": inputs[0],
                            "options": args.get("options") or {},
                        }
                    ]
                },
            ),
            False,
        )
    items = [
        {
            "index": index,
            "input": {"value": value},
            "status": "ok",
            "data": {"videos": [{"id": f"v{index}"}]},
            "meta": {"latency_ms": 5, "credits_charged": 1},
        }
        for index, value in enumerate(inputs)
    ]
    return (
        batch_text(
            "batch-sync",
            "completed",
            total=len(inputs),
            items=items,
        ),
        False,
    )


class FakeMcpState:
    def __init__(
        self,
        endpoints: List[Dict[str, Any]],
        scrape_handler: Callable[[Dict[str, Any], Optional[str]], Tuple[str, bool]],
        batch_handler: Optional[
            Callable[[str, Optional[str]], Tuple[str, bool]]
        ] = None,
        *,
        sse: bool = False,
        scrape_http_error: Optional[int] = None,
    ) -> None:
        self.endpoints = {ep["id"]: ep for ep in endpoints}
        self.catalog_text = render_catalog(endpoints)
        self.describe_texts = {ep["id"]: render_describe(ep) for ep in endpoints}
        self.scrape_handler = scrape_handler
        self.batch_handler = batch_handler
        self.sse = sse
        self.scrape_http_error = scrape_http_error
        self.lock = threading.Lock()
        self.requests: List[Dict[str, Any]] = []
        self.scrape_calls: List[Dict[str, Any]] = []
        self.batch_calls: List[Dict[str, Any]] = []
        self.initialized = False


class FakeMcpHandler(BaseHTTPRequestHandler):
    server_version = "FakeDatapalMcp/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(
        self,
        status: int,
        payload: Optional[Dict[str, Any]] = None,
        *,
        sse: bool = False,
    ) -> None:
        if payload is None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps(payload, separators=(",", ":"))
        if sse:
            data = f"event: message\ndata: {body}\n\n".encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream")
        else:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        state: FakeMcpState = self.server.state  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length)
        try:
            message = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send(
                400,
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "parse error"},
                },
            )
            return
        method = message.get("method")
        auth = self.headers.get("Authorization")
        with state.lock:
            state.requests.append(
                {
                    "method": method,
                    "auth": auth,
                    "headers": dict(self.headers),
                    "body": message,
                }
            )
        if method == "initialize":
            with state.lock:
                state.initialized = True
            self._send(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": message.get("id"),
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "fake-datapal", "version": "1.0"},
                    },
                },
                sse=state.sse,
            )
            return
        if method == "notifications/initialized":
            self._send(202)
            return
        if method != "tools/call":
            self._send(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": message.get("id"),
                    "error": {"code": -32601, "message": "method not found"},
                },
            )
            return
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "scrape":
            with state.lock:
                state.scrape_calls.append({"args": args, "auth": auth})
            if state.scrape_http_error is not None:
                self._send(
                    state.scrape_http_error,
                    {"error": {"message": f"upstream {state.scrape_http_error} failure"}},
                )
                return
        if not state.initialized:
            result: Dict[str, Any] = {
                "isError": True,
                "content": [{"type": "text", "text": "not initialized"}],
            }
        elif name == "list_endpoints":
            if args.get("platform") != PLATFORM:
                result = {
                    "isError": True,
                    "content": [
                        {
                            "type": "text",
                            "text": f"Unknown platform {args.get('platform')!r}",
                        }
                    ],
                }
            else:
                result = {"content": [{"type": "text", "text": state.catalog_text}]}
        elif name == "describe_endpoint":
            normalized = normalize_endpoint(str(args.get("endpoint") or ""))
            text = state.describe_texts.get(normalized)
            if text is None:
                result = {
                    "isError": True,
                    "content": [
                        {
                            "type": "text",
                            "text": f"Unknown endpoint {args.get('endpoint')!r}.",
                        }
                    ],
                }
            else:
                result = {"content": [{"type": "text", "text": text}]}
        elif name == "scrape":
            inputs = args.get("inputs") or []
            if auth != f"Bearer {SECRET}":
                text, is_error = (
                    "Invalid API key: the Authorization Bearer credential was rejected by Datapal.",
                    True,
                )
            elif len(inputs) > 20:
                text, is_error = (
                    f"Too many inputs ({len(inputs)}). Maximum per call is 20; split into several calls.",
                    True,
                )
            else:
                text, is_error = state.scrape_handler(args, auth)
            result = {"content": [{"type": "text", "text": text}]}
            if is_error:
                result["isError"] = True
        elif name == "get_batch":
            with state.lock:
                state.batch_calls.append({"args": args, "auth": auth})
            if auth != f"Bearer {SECRET}":
                text, is_error = (
                    "Invalid API key: the Authorization Bearer credential was rejected by Datapal.",
                    True,
                )
            elif state.batch_handler is None:
                text, is_error = "Batch lookup failed", True
            else:
                text, is_error = state.batch_handler(str(args.get("batch_id") or ""), auth)
            result = {"content": [{"type": "text", "text": text}]}
            if is_error:
                result["isError"] = True
        else:
            result = {
                "isError": True,
                "content": [{"type": "text", "text": f"Unknown tool {name!r}"}],
            }
        self._send(
            200,
            {"jsonrpc": "2.0", "id": message.get("id"), "result": result},
            sse=state.sse,
        )


@contextmanager
def fake_mcp(
    endpoints: Optional[List[Dict[str, Any]]] = None,
    scrape_handler: Optional[
        Callable[[Dict[str, Any], Optional[str]], Tuple[str, bool]]
    ] = None,
    batch_handler: Optional[
        Callable[[str, Optional[str]], Tuple[str, bool]]
    ] = None,
    *,
    sse: bool = False,
    scrape_http_error: Optional[int] = None,
):
    state = FakeMcpState(
        endpoints if endpoints is not None else ENDPOINTS,
        scrape_handler if scrape_handler is not None else default_scrape_handler,
        batch_handler,
        sse=sse,
        scrape_http_error=scrape_http_error,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMcpHandler)
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/authed/mcp"
    try:
        yield url, state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


MANAGED_ENV = (
    "DATAPAL_API_KEY",
    "DATAPAL_MCP_URL",
    "DATAPAL_MCP_TIMEOUT",
)


@contextmanager
def managed_env(**values: Any):
    previous = {name: os.environ.get(name) for name in MANAGED_ENV}
    try:
        for name in MANAGED_ENV:
            if name in values:
                value = values[name]
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = str(value)
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def run_cli(argv: List[str], stdin_text: str = "") -> Tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    rc = instagram_profiles.main(
        argv,
        stdout=out,
        stderr=err,
        stdin=io.StringIO(stdin_text),
    )
    return rc, out.getvalue(), err.getvalue()


def scrape_mode_args() -> List[str]:
    return ["--mode", SCRAPE_MODE] if SCRAPE_MODE else []


class InstagramProfilesScraperTests(unittest.TestCase):
    def test_modes_resolve_renamed_endpoints_without_key(self) -> None:
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                for mode, expected in MODE_ENDPOINTS.items():
                    with self.subTest(mode=mode):
                        rc, out, err = run_cli(
                            ["--mode", mode, "--dry-run", *MODE_INPUTS[mode]]
                        )
                        self.assertEqual(rc, 0, err)
                        plan = json.loads(out)
                        self.assertEqual(plan["tool"], "scrape")
                        self.assertEqual(plan["endpoint"]["id"], expected)
                        self.assertEqual(plan["selected_by"], {"mode": mode})
                        self.assertEqual(
                            plan["arguments"]["inputs"], MODE_INPUTS[mode]
                        )
                        self.assertEqual(plan["arguments"]["options"], {})
                rc, out, err = run_cli(["--dry-run", "@creator"])
                self.assertEqual(rc, 0, err)
                default_plan = json.loads(out)
                self.assertEqual(
                    default_plan["endpoint"]["id"], MODE_ENDPOINTS[DEFAULT_MODE]
                )
                self.assertEqual(default_plan["selected_by"], {"mode": DEFAULT_MODE})
            self.assertEqual(state.scrape_calls, [])
            self.assertEqual(state.batch_calls, [])
            self.assertTrue(all(req["auth"] is None for req in state.requests))

    def test_scrapes_renamed_endpoint_with_validated_options(self) -> None:
        captured: Dict[str, Any] = {}

        def scrape_handler(
            args: Dict[str, Any], auth: Optional[str]
        ) -> Tuple[str, bool]:
            captured.update(args)
            captured["auth"] = auth
            return (
                single_result_text(
                    args["inputs"][0], {"items": [{"id": "v1", "options": args.get("options")}]}
                ),
                False,
            )

        with fake_mcp(scrape_handler=scrape_handler) as (url, state):
            with tempfile.TemporaryDirectory() as tmp:
                output_path = Path(tmp) / "nested" / "result.json"
                with managed_env(
                    DATAPAL_MCP_URL=url,
                    DATAPAL_API_KEY=SECRET,
                ):
                    rc, out, err = run_cli(
                        [
                            *scrape_mode_args(),
                            "@creator",
                            *OPTION_ARGS,
                            "--output",
                            str(output_path),
                        ]
                    )
                self.assertEqual(rc, 0, err)
                self.assertEqual(captured["endpoint"], SCRAPE_ENDPOINT)
                self.assertEqual(captured["inputs"], ["@creator"])
                self.assertEqual(captured["options"], EXPECTED_OPTIONS)
                self.assertEqual(captured["auth"], f"Bearer {SECRET}")
                parsed = json.loads(out)
                self.assertEqual(parsed["status"], "ok")
                self.assertEqual(output_path.read_text(encoding="utf-8"), out)
                self.assertIn(SCRAPE_ENDPOINT, err)
                self.assertIn("saved output", err)
                self.assertNotIn(SECRET, out + err)

            methods = [req["method"] for req in state.requests]
            self.assertEqual(
                methods[:2], ["initialize", "notifications/initialized"]
            )
            tool_calls = [
                req for req in state.requests if req["method"] == "tools/call"
            ]
            names = [req["body"]["params"]["name"] for req in tool_calls]
            self.assertEqual(
                names[:3], ["list_endpoints", "describe_endpoint", "scrape"]
            )
            self.assertIsNone(tool_calls[0]["auth"])
            self.assertIsNone(tool_calls[1]["auth"])
            self.assertEqual(tool_calls[2]["auth"], f"Bearer {SECRET}")
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(state.batch_calls, [])

    def test_endpoint_override_accepts_path_and_keeps_canonical_id(self) -> None:
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(
                    [
                        "--dry-run",
                        "--endpoint",
                        OVERRIDE_ENDPOINT_ARG,
                        *OVERRIDE_OPTION_ARGS,
                        "creator-a",
                        "creator-b",
                    ]
                )
            self.assertEqual(rc, 0, err)
            plan = json.loads(out)
            self.assertEqual(plan["endpoint"]["id"], SCRAPE_ENDPOINT)
            self.assertEqual(plan["selected_by"], {"endpoint_override": True})
            self.assertEqual(plan["arguments"]["endpoint"], SCRAPE_ENDPOINT)
            self.assertEqual(plan["arguments"]["options"], EXPECTED_OVERRIDE_OPTIONS)
            self.assertEqual(
                plan["arguments"]["inputs"], ["creator-a", "creator-b"]
            )
            self.assertEqual(state.scrape_calls, [])

    def test_option_errors_come_from_live_catalog_and_spend_no_credits(self) -> None:
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                for extra, expected in OPTION_ERROR_CASES:
                    with self.subTest(extra=extra):
                        rc, out, err = run_cli(["--dry-run", *extra])
                        self.assertEqual(rc, 2, err)
                        self.assertEqual(out, "")
                        self.assertIn(expected, err)
                        self.assertNotIn(SECRET, err)
            self.assertEqual(state.scrape_calls, [])
            self.assertEqual(state.batch_calls, [])

    def test_missing_api_key_fails_before_any_network_call(self) -> None:
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(["@creator"])
            self.assertEqual(rc, 2)
            self.assertEqual(out, "")
            self.assertIn("DATAPAL_API_KEY is not set", err)
            self.assertIn("https://datapal.dev/dashboard/keys", err)
            self.assertEqual(state.requests, [])

    def test_tool_error_is_scrubbed_and_not_retried(self) -> None:
        secret_error = f"Invalid API key: the Authorization Bearer {SECRET} was rejected by Datapal."

        def scrape_handler(
            args: Dict[str, Any], auth: Optional[str]
        ) -> Tuple[str, bool]:
            return secret_error, True

        with fake_mcp(scrape_handler=scrape_handler) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli(["@creator"])
            self.assertEqual(rc, 1)
            self.assertEqual(out, "")
            self.assertIn("Invalid API key", err)
            self.assertNotIn(SECRET, out + err)
            self.assertNotIn("Bearer test", out + err)
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(state.batch_calls, [])

    def test_scrape_http_error_is_reported_without_retry(self) -> None:
        with fake_mcp(scrape_http_error=502) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli([*scrape_mode_args(), "@creator"])
            self.assertEqual(rc, 1)
            self.assertEqual(out, "")
            self.assertIn("server_error", err)
            self.assertIn("upstream 502 failure", err)
            self.assertNotIn("do not automatically", err)
            self.assertNotIn(SECRET, out + err)
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(state.batch_calls, [])

    def test_queued_batch_is_returned_without_polling(self) -> None:
        queued = batch_text("batch-123", "queued", done=0, ok=0)
        with fake_mcp(
            scrape_handler=lambda args, auth: (queued, False)
        ) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli([*scrape_mode_args(), "a", "b"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(out.rstrip("\n"), queued)
            self.assertEqual(json.loads(out)["status"], "queued")
            self.assertNotIn("poll", err.lower())
            self.assertNotIn(SECRET, out + err)
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(state.batch_calls, [])

    def test_more_than_20_inputs_are_sent_in_one_call(self) -> None:
        inputs = [f"creator-{index:02d}" for index in range(21)]
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli([*scrape_mode_args(), *inputs])
            self.assertEqual(rc, 1)
            self.assertEqual(out, "")
            self.assertIn("Too many inputs (21)", err)
            self.assertIn("Maximum per call is 20", err)
            self.assertNotIn(SECRET, out + err)
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(len(state.scrape_calls[0]["args"]["inputs"]), 21)
            self.assertEqual(state.batch_calls, [])

    def test_truncated_response_is_passed_through_verbatim(self) -> None:
        raw = single_result_text("@creator", {"videos": [{"id": "v1"}]})[:120]
        raw += TRUNCATION_MARKER
        with fake_mcp(
            scrape_handler=lambda args, auth: (raw, False)
        ) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli([*scrape_mode_args(), "@creator"])
            self.assertEqual(rc, 0)
            self.assertEqual(out.rstrip("\n"), raw)
            self.assertNotIn("warning", err.lower())
            self.assertNotIn("truncated", err.lower())
            self.assertNotIn("partial", err.lower())
            self.assertNotIn(SECRET, out + err)
            self.assertEqual(len(state.scrape_calls), 1)
            self.assertEqual(state.batch_calls, [])

    def test_inputs_from_file_stdin_are_cleaned_and_deduped(self) -> None:
        with fake_mcp() as (url, state):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "profiles.txt"
                path.write_text(
                    "# demo profiles\n@creator-a\n@creator-b\n@creator-a\n\n",
                    encoding="utf-8",
                )
                with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                    rc, out, err = run_cli(
                        ["--dry-run", str(path), "-"],
                        stdin_text="@creator-b\n@creator-c\n# minified comment\n",
                    )
            self.assertEqual(rc, 0, err)
            plan = json.loads(out)
            self.assertEqual(
                plan["arguments"]["inputs"],
                ["@creator-a", "@creator-b", "@creator-c"],
            )
            self.assertEqual(state.scrape_calls, [])

    def test_list_describe_and_get_batch_flags(self) -> None:
        completed = batch_text("batch-1", "completed", total=0, done=0, ok=0)
        with fake_mcp(
            batch_handler=lambda batch_id, auth: (completed, False)
        ) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(["--list"])
                self.assertEqual(rc, 0, err)
                self.assertEqual(out.strip(), state.catalog_text)
                rc, out, err = run_cli(["--describe", DESCRIBE_TARGET])
                self.assertEqual(rc, 0, err)
                self.assertIn(DESCRIBE_TARGET, out)
                self.assertIn(DESCRIBE_SNIPPET, out)
                self.assertTrue(all(req["auth"] is None for req in state.requests))

            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=SECRET):
                rc, out, err = run_cli(["--get-batch", "batch-1"])
                self.assertEqual(rc, 0, err)
                self.assertEqual(json.loads(out)["status"], "completed")
            self.assertEqual(state.scrape_calls, [])
            self.assertEqual(len(state.batch_calls), 1)
            self.assertEqual(state.batch_calls[0]["auth"], f"Bearer {SECRET}")

    def test_unknown_mode_and_unknown_endpoint_errors(self) -> None:
        with fake_mcp() as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(["--mode", "nope", "@creator"])
                self.assertEqual(rc, 2)
                self.assertIn(EXPECTED_MODES_LINE, err)
                self.assertEqual(state.requests, [])
                rc, out, err = run_cli(
                    ["--dry-run", "--endpoint", "not.real", "@creator"]
                )
                self.assertEqual(rc, 1)
                self.assertIn("Unknown endpoint", err)
                self.assertEqual(state.scrape_calls, [])

    def test_sse_responses_and_tie_handling(self) -> None:
        with fake_mcp(sse=True) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(["--dry-run", "@creator"])
                self.assertEqual(rc, 0, err)
                self.assertEqual(
                    json.loads(out)["endpoint"]["id"],
                    MODE_ENDPOINTS[DEFAULT_MODE],
                )
                self.assertEqual(state.scrape_calls, [])

        with fake_mcp(endpoints=TIED_ENDPOINTS) as (url, state):
            with managed_env(DATAPAL_MCP_URL=url, DATAPAL_API_KEY=None):
                rc, out, err = run_cli(["--dry-run", "@creator"])
                self.assertEqual(rc, 2)
                self.assertIn("matched more than one endpoint", err)
                for tied_id in TIED_IDS:
                    self.assertIn(tied_id, err)
                self.assertIn("--endpoint", err)
                self.assertEqual(state.scrape_calls, [])


if __name__ == "__main__":
    unittest.main()
