"""
System Monitor plugin handler.

Actions: get_system_stats, list_processes
Uses: psutil

Read-only — Tier 0 (no confirmation needed).
"""

import logging
import platform
from datetime import datetime

import psutil

logger = logging.getLogger(__name__)


async def get_system_stats() -> dict:
    """Get current CPU, memory, disk, and network stats."""
    try:
        cpu_percent = psutil.cpu_percent(interval=0.5)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        # Uptime
        boot_time = datetime.fromtimestamp(psutil.boot_time())
        uptime = datetime.now() - boot_time
        uptime_str = str(uptime).split(".")[0]  # Remove microseconds

        # Network connectivity check
        net_io = psutil.net_io_counters()

        return {
            "success": True,
            "cpu_percent": cpu_percent,
            "cpu_count": psutil.cpu_count(),
            "memory_total_gb": round(memory.total / (1024 ** 3), 1),
            "memory_used_gb": round(memory.used / (1024 ** 3), 1),
            "memory_percent": memory.percent,
            "disk_total_gb": round(disk.total / (1024 ** 3), 1),
            "disk_used_gb": round(disk.used / (1024 ** 3), 1),
            "disk_percent": disk.percent,
            "network_sent_mb": round(net_io.bytes_sent / (1024 ** 2), 1),
            "network_recv_mb": round(net_io.bytes_recv / (1024 ** 2), 1),
            "uptime": uptime_str,
            "os": f"{platform.system()} {platform.release()}",
            "message": f"CPU: {cpu_percent}% | RAM: {memory.percent}% | Disk: {disk.percent}%",
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to get system stats: {str(e)}",
        }


async def list_processes(sort_by: str = "cpu", limit: int = 10) -> dict:
    """List top processes by CPU or memory usage."""
    try:
        sort_by = sort_by.lower() if sort_by else "cpu"
        limit = max(1, min(50, int(limit) if limit else 10))

        processes = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                info = proc.info
                processes.append({
                    "pid": info["pid"],
                    "name": info["name"],
                    "cpu_percent": info["cpu_percent"] or 0,
                    "memory_percent": round(info["memory_percent"] or 0, 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Sort
        sort_key = "cpu_percent" if sort_by == "cpu" else "memory_percent"
        processes.sort(key=lambda p: p[sort_key], reverse=True)
        top = processes[:limit]

        return {
            "success": True,
            "processes": top,
            "total_processes": len(processes),
            "message": f"Top {limit} processes by {sort_by.upper()}",
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to list processes: {str(e)}",
        }
