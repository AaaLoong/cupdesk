"""商品事实边界和中德双语检索。可独立通过 stdio 暴露同一只读工具。"""

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ToolAnnotations

from .agents import lookup_facts

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "cup-450.json"


def fact_server(catalog):
    server = FastMCP("Cupdesk Catalog")

    @server.tool(name="lookup_facts", annotations=ToolAnnotations(readOnlyHint=True))
    def lookup(sku: str) -> dict[str, dict[str, str | int]]:
        """按当前商品的 SKU 查询已核准的容量与部件清洗方式。"""
        return lookup_facts(sku, catalog)

    return server


async def read_facts(server: FastMCP, sku: str) -> dict:
    async with create_connected_server_and_client_session(server) as client:
        catalog = await client.list_tools()
        tool = next((tool for tool in catalog.tools if tool.name == "lookup_facts"), None)
        if tool is None or set(tool.inputSchema["properties"]) != {"sku"}:
            raise RuntimeError("商品资料工具与约定不符。")
        result = await client.call_tool("lookup_facts", {"sku": sku})
        if result.isError or not result.structuredContent:
            raise RuntimeError("读取商品资料失败。")
        facts = result.structuredContent
        if "FACT-CARE" not in facts or "FACT-VOL" not in facts:
            raise RuntimeError("商品资料不完整。")
        return facts


if __name__ == "__main__":
    sample = json.loads(SOURCE.read_text("utf-8"))
    fact_server({k: sample[k] for k in ("product", "facts")}).run(transport="stdio")
