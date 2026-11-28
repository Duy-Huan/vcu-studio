import httpx

from vcu_studio.mcp_server import probe_sse


def test_probe_sse_ok_and_failures() -> None:
    ok = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b""))
    assert probe_sse("http://x/sse", transport=ok) is None
    wrong = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/html"}))
    assert "SSE" in (probe_sse("http://x/sse", transport=wrong) or "")
    assert probe_sse("http://x/sse", transport=httpx.MockTransport(lambda r: httpx.Response(404))) == "HTTP 404"

    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    assert probe_sse("http://x/sse", transport=httpx.MockTransport(boom)) == "refused"

    def silent(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("")

    assert probe_sse("http://x/sse", transport=httpx.MockTransport(silent)) == "ReadTimeout"
