import pytest
from mcp import Client

from codehealth.server import mcp
from tests import samples
from tests.conftest import Repo

pytestmark = pytest.mark.anyio


async def test_lists_four_read_only_tools():
    async with Client(mcp, raise_exceptions=True) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == {"code_health_review", "delta_review", "list_hotspots", "change_coupling"}
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert all(t.output_schema for t in tools)


async def test_delta_review_over_mcp(repo: Repo):
    repo.commit({"pkg/mod.py": samples.NESTED})
    repo.write("pkg/mod.py", samples.NESTED_WORSE)
    async with Client(mcp, raise_exceptions=True) as client:
        result = await client.call_tool("delta_review", {"repo": str(repo.root)})
    data = result.structured_content
    assert data is not None
    assert data["verdict"] == "fail"
    assert data["files"][0]["smells_worse"][0]["function"] == "parse"
    assert "fail" in data["summary"]


async def test_review_hotspots_and_coupling_over_mcp(repo: Repo):
    repo.commit({"a.py": samples.NESTED, "b.py": samples.CLEAN})
    async with Client(mcp, raise_exceptions=True) as client:
        review = await client.call_tool("code_health_review", {"repo": str(repo.root), "detail": True})
        hotspots = await client.call_tool("list_hotspots", {"repo": str(repo.root), "since": "10 years ago"})
        coupling = await client.call_tool("change_coupling", {"repo": str(repo.root), "since": "10 years ago"})
    assert review.structured_content is not None and review.structured_content["files_analysed"] == 2
    assert hotspots.structured_content is not None and hotspots.structured_content["commits_analysed"] == 1
    assert coupling.structured_content is not None and coupling.structured_content["pairs"] == []


async def test_not_a_repo_is_a_tool_error(tmp_path):
    async with Client(mcp) as client:
        result = await client.call_tool("code_health_review", {"repo": str(tmp_path)})
    assert result.is_error
    assert "CH001" in str(result.content)
