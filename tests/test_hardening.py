"""Retries, rate limits, cost tracking, concurrent crawling and experiment statistics."""
import os
import time

import pytest

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from geokit import audit, compare, costs  # noqa: E402
from geokit import engines as eng  # noqa: E402
from tests.server import start  # noqa: E402


class FakeResp:
    def __init__(self, status, data=None, headers=None, text=""):
        self.status_code, self._data, self.headers, self.text = status, data, headers or {}, text

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def post(self, url, **kw):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_post_json_retries_then_succeeds():
    import requests
    waits = []
    s = FakeSession([FakeResp(429, headers={"retry-after": "3"}), requests.ConnectionError("reset"),
                     FakeResp(503), FakeResp(200, {"ok": 1})])
    data, attempts = eng.post_json("u", {}, {}, "X", retries=4, sleep=waits.append, session=s)
    assert data == {"ok": 1} and attempts == 4
    assert waits[0] == 3.0 and len(waits) == 3  # Retry-After honoured, then backoff


def test_post_json_fails_fast_on_client_error_and_gives_up():
    s = FakeSession([FakeResp(401, text="bad key")])
    with pytest.raises(eng.EngineError) as e:
        eng.post_json("u", {}, {}, "X", retries=4, sleep=lambda w: None, session=s)
    assert s.calls == 1 and "401" in str(e.value)
    s = FakeSession([FakeResp(529)] * 3)
    with pytest.raises(eng.EngineError) as e:
        eng.post_json("u", {}, {}, "X", retries=2, sleep=lambda w: None, session=s)
    assert e.value.attempts == 3 and "gave up" in str(e.value)


def test_rate_limiter_spaces_calls():
    rl = eng.RateLimiter(rpm=600)  # one every 0.1s
    t0 = time.monotonic()
    for _ in range(4):
        rl.wait()
    assert time.monotonic() - t0 >= 0.29


def test_costs():
    u = {"input_tokens": 10_000, "output_tokens": 2_000, "searches": 3}
    c = costs.cost_of("claude", "claude-opus-5-5", u)
    assert c == pytest.approx(0.04 + 0.04 + 0.03)
    assert costs.cost_of("openai", "gpt-x", u) is None  # no guessed prices
    assert costs.cost_of("openai", "gpt-x-2026-05-01", u, {"gpt-x": {"input_per_mtok": 1, "output_per_mtok": 2}}) \
        == pytest.approx(0.01 + 0.004)
    assert costs.cost_of("perplexity", "sonar", {"cost_usd": 0.0123}) == 0.0123
    recs = [{"engine": "claude", "answer": {"model": "claude-opus-5-5", "usage": u, "attempts": 2}},
            {"engine": "openai", "answer": {"model": "gpt-x", "usage": u}},
            {"engine": "openai", "answer": {"model": "gpt-x", "error": "boom"}}]
    s = costs.summarise(recs)
    assert s["all"]["answers"] == 3 and s["all"]["unpriced"] == 1 and s["all"]["errors"] == 1
    assert s["claude"]["retries"] == 1 and s["all"]["cost_usd"] == pytest.approx(0.11)


def test_paired_test_and_bh():
    before = {f"p{i}": 0.0 for i in range(10)}
    after = {f"p{i}": 1.0 if i < 9 else 0.0 for i in range(10)}
    t = compare.paired_test(before, after)
    assert t["p_value"] < 0.01 and t["mean_change"] == 0.9 and t["ci95"][0] > 0.5
    mixed = {f"p{i}": 1.0 if i % 2 else 0.0 for i in range(10)}
    swapped = {f"p{i}": 0.0 if i % 2 else 1.0 for i in range(10)}
    assert compare.paired_test(mixed, swapped)["p_value"] > 0.5
    assert compare.bh_qvalues([0.01, 0.04, None, 0.03]) == [0.03, 0.04, None, 0.04]


def test_concurrent_crawl_matches_serial():
    srv, url = start()
    try:
        a = audit.run(url + "/", max_pages=20, workers=1)
        b = audit.run(url + "/", max_pages=20, workers=6)
    finally:
        srv.shutdown()
    pa = [p["url"] for p in a["pages"]]
    pb = [p["url"] for p in b["pages"]]
    assert pa == pb
    assert a["issue_counts"] == b["issue_counts"]
