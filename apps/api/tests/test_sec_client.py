import asyncio
import os
import time
from itertools import pairwise

import httpx
import pytest

from providers import sec
from providers.sec import SecClient, SecError, SecNotFound

FACTS = {"cik": 7, "facts": {}}


class Source:
    """Simulierte SEC: `answer` ist die nächste Antwort oder ein Fehler."""

    def __init__(self, folder):
        self.requests, self.answer = [], httpx.Response(200, json=FACTS)
        self.client = SecClient("Test test@example.com", folder, httpx.MockTransport(self.reply))

    def reply(self, request):
        self.requests.append((time.monotonic(), request))
        if isinstance(self.answer, Exception):
            raise self.answer
        return httpx.Response(self.answer.status_code, content=self.answer.content,
                              headers=self.answer.headers)

    def facts(self, cik=7):
        return asyncio.run(self.client.company_facts(cik))


@pytest.fixture
def source(tmp_path):
    return Source(tmp_path)


def make_old(folder, hours):
    path = folder / "facts-7.json"
    os.utime(path, (time.time() - hours * 3600,) * 2)


def test_user_agent_is_sent(source):
    source.facts()
    assert source.requests[0][1].headers["User-Agent"] == "Test test@example.com"


def test_cache_expires(source, tmp_path):
    source.facts()
    make_old(tmp_path, 5)
    source.facts()
    assert len(source.requests) == 1
    make_old(tmp_path, 7)
    source.facts()
    assert len(source.requests) == 2


@pytest.mark.parametrize("body", [b"<html>Wartung</html>", b'{"cik":7,', b"", b"{}", b"[]"])
def test_unusable_answer_is_not_cached(source, body, monkeypatch):
    monkeypatch.setattr(sec, "PAUSE_AFTER_ERROR", 0)
    source.answer = httpx.Response(200, content=body)
    with pytest.raises(SecError):
        source.facts()
    source.answer = httpx.Response(200, json=FACTS)
    assert source.facts().data == FACTS


def test_damaged_cache_file_is_replaced(source, tmp_path):
    (tmp_path / "facts-7.json").write_text('{"cik":7,')
    assert source.facts().data == FACTS


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.ConnectTimeout("weg")])
def test_old_copy_is_used_while_sec_is_down(source, tmp_path, failure):
    source.facts()
    make_old(tmp_path, 30)
    source.answer = failure
    found = source.facts()
    assert found.data == FACTS
    assert time.time() - found.fetched_at.timestamp() > 29 * 3600


def test_failure_is_not_repeated_immediately(source):
    source.answer = httpx.Response(503)
    for _ in range(3):
        with pytest.raises(SecError):
            source.facts()
    assert len(source.requests) == 1


def test_all_requests_pause_when_blocked(source):
    source.answer = httpx.Response(429, headers={"Retry-After": "600"})
    for cik in (7, 8, 9):
        with pytest.raises(SecError):
            source.facts(cik)
    assert len(source.requests) == 1


def test_missing_company_is_reported_as_such(source):
    source.answer = httpx.Response(404)
    with pytest.raises(SecNotFound):
        source.facts()
    with pytest.raises(SecError) as error:
        asyncio.run(source.client.cik("AAPL"))
    assert not isinstance(error.value, SecNotFound)


def test_requests_keep_their_distance(source):
    async def many():
        await asyncio.gather(*(source.client.company_facts(cik) for cik in range(5)))

    asyncio.run(many())
    times = [moment for moment, _ in source.requests]
    assert min(b - a for a, b in pairwise(times)) > sec.MIN_INTERVAL * 0.8


@pytest.mark.parametrize("contact", ["", "Jörg joerg@example.com"])
def test_unusable_contact_is_explained(tmp_path, contact):
    client = SecClient(contact or " ", tmp_path, httpx.MockTransport(lambda _: None))
    with pytest.raises(SecError, match="SEC_USER_AGENT"):
        asyncio.run(client.company_facts(7))


def test_locked_cache_file_does_not_break_the_answer(source, monkeypatch, tmp_path):
    def locked(*_):
        raise PermissionError

    monkeypatch.setattr("pathlib.Path.replace", locked)
    assert source.facts().data == FACTS
    assert not list(tmp_path.glob("*.tmp"))
