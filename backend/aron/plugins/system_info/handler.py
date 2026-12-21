"""
System Info plugin handler.

Actions: get_system_info, list_processes
Uses: psutil
"""

import platform
from datetime import datetime, timedelta

import psutil


def _format_bytes(b: int) -> str:
    """Format bytes to human-readable string."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if b < 1024.0:
            return f"{b:.1f} {unit}"
        b /= 1024.0
    return f"{b:.1f} PB"


async def get_system_info() -> dict:
    """Get comprehensive system information."""
    # CPU
    cpu_percent = psutil.cpu_percent(interval=0.5)
    cpu_count = psutil.cpu_count()
    cpu_freq = psutil.cpu_freq()

    # Memory
    mem = psutil.virtual_memory()

    # Disk
    disk = psutil.disk_usage("/")

    # Uptime
    boot_time = datetime.fromtimestamp(psutil.boot_time())
    uptime = datetime.now() - boot_time
    uptime_str = str(timedelta(seconds=int(uptime.total_seconds())))

    # Battery (may not exist on desktops)
    battery_info = None
    try:
        battery = psutil.sensors_battery()
        if battery:
            battery_info = {
                "percent": battery.percent,
                "plugged_in": battery.power_plugged,
                "time_left": str(timedelta(seconds=battery.secsleft)) if battery.secsleft > 0 else "Calculating...",
            }
    except Exception:
        pass

    # Network
    net = psutil.net_io_counters()

    info = {
        "success": True,
        "system": {
            "os": f"{platform.system()} {platform.release()}",
            "version": platform.version(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "hostname": platform.node(),
        },
        "cpu": {
            "usage_percent": cpu_percent,
            "cores": cpu_count,
            "frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
        },
        "memory": {
            "total": _format_bytes(mem.total),
            "used": _format_bytes(mem.used),
            "available": _format_bytes(mem.available),
            "usage_percent": mem.percent,
        },
        "disk": {
            "total": _format_bytes(disk.total),
            "used": _format_bytes(disk.used),
            "free": _format_bytes(disk.free),
            "usage_percent": round(disk.percent, 1),
        },
        "uptime": uptime_str,
        "battery": battery_info,
        "network": {
            "bytes_sent": _format_bytes(net.bytes_sent),
            "bytes_recv": _format_bytes(net.bytes_recv),
        },
        "message": (
            f"CPU: {cpu_percent}% | RAM: {mem.percent}% ({_format_bytes(mem.used)}/{_format_bytes(mem.total)}) | "
            f"Disk: {disk.percent}% | Uptime: {uptime_str}"
        ),
    }

    return info


async def list_processes(sort_by: str = "memory", limit: int = 15) -> dict:
    """List running processes sorted by memory or CPU usage."""
    sort_by = sort_by or "memory"
    limit = limit or 15

    processes = []
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "status"]):
        try:
            info = proc.info
            mem = info.get("memory_info")
            processes.append({
                "pid": info["pid"],
                "name": info["name"],
                "cpu_percent": info.get("cpu_percent", 0) or 0,
                "memory_mb": round(mem.rss / (1024 * 1024), 1) if mem else 0,
                "status": info.get("status", "unknown"),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # Sort
    if sort_by == "cpu":
        processes.sort(key=lambda p: p["cpu_percent"], reverse=True)
    else:
        processes.sort(key=lambda p: p["memory_mb"], reverse=True)

    top = processes[:limit]

    return {
        "success": True,
        "processes": top,
        "total_count": len(processes),
        "message": f"Top {len(top)} processes by {sort_by} (out of {len(processes)} total)",
    }
