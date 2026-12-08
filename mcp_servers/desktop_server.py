import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from core.permissions import check_permission

mcp = FastMCP("Dobby Desktop")

@mcp.tool()
def get_system_status() -> dict:
    """Get the laptop's current CPU and RAM usage."""

    permission = check_permission("get_system_status")
    if not permission["allowed"]:
        raise PermissionError(f"System status: {permission['status']}")

    ram = psutil.virtual_memory()

    return {
        "cpu_percent": psutil.cpu_percent(interval=1),
        "ram_percent": ram.percent,
        "total_ram_gb": round(ram.total / 1024**3, 2),
        "available_ram_gb": round(ram.available / 1024**3, 2)
    }

if __name__ == "__main__":
    mcp.run(transport="stdio")
