"""
System Control plugin handler.

Actions: launch_app, close_app, set_volume, toggle_mute, take_screenshot
Uses: subprocess, pycaw (volume), pyautogui (screenshot)
"""

import asyncio
import logging
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Comprehensive App / Protocol / Web Mapping ──────────────────────────────

APP_MAP = {
    # ── AI / ML ──────────────────────────────────────────────────────────
    "chatgpt": {"protocol": "chatgpt:", "url": "https://chatgpt.com", "exe": "ChatGPT.exe"},
    "openai": {"url": "https://platform.openai.com"},
    "claude": {"url": "https://claude.ai"},
    "gemini": {"url": "https://gemini.google.com"},
    "perplexity": {"url": "https://perplexity.ai"},
    "midjourney": {"url": "https://midjourney.com"},
    "hugging face": {"url": "https://huggingface.co"},
    "huggingface": {"url": "https://huggingface.co"},
    "copilot": {"url": "https://copilot.microsoft.com"},
    "bard": {"url": "https://gemini.google.com"},

    # ── Coding / Dev Platforms ───────────────────────────────────────────
    "leetcode": {"url": "https://leetcode.com"},
    "hackerrank": {"url": "https://hackerrank.com"},
    "codeforces": {"url": "https://codeforces.com"},
    "codechef": {"url": "https://codechef.com"},
    "hackerearth": {"url": "https://hackerearth.com"},
    "atcoder": {"url": "https://atcoder.jp"},
    "geeksforgeeks": {"url": "https://geeksforgeeks.org"},
    "gfg": {"url": "https://geeksforgeeks.org"},
    "stackoverflow": {"url": "https://stackoverflow.com"},
    "stack overflow": {"url": "https://stackoverflow.com"},
    "github": {"url": "https://github.com"},
    "gitlab": {"url": "https://gitlab.com"},
    "bitbucket": {"url": "https://bitbucket.org"},
    "codepen": {"url": "https://codepen.io"},
    "codesandbox": {"url": "https://codesandbox.io"},
    "replit": {"url": "https://replit.com"},
    "jsfiddle": {"url": "https://jsfiddle.net"},
    "npm": {"url": "https://npmjs.com"},
    "pypi": {"url": "https://pypi.org"},
    "docker hub": {"url": "https://hub.docker.com"},
    "vercel": {"url": "https://vercel.com"},
    "netlify": {"url": "https://netlify.com"},
    "heroku": {"url": "https://heroku.com"},
    "railway": {"url": "https://railway.app"},
    "render": {"url": "https://render.com"},
    "supabase": {"url": "https://supabase.com"},
    "firebase": {"url": "https://console.firebase.google.com"},
    "aws": {"url": "https://console.aws.amazon.com"},
    "azure": {"url": "https://portal.azure.com"},
    "gcp": {"url": "https://console.cloud.google.com"},
    "digitalocean": {"url": "https://cloud.digitalocean.com"},

    # ── Social / Communication ───────────────────────────────────────────
    "whatsapp": {"protocol": "whatsapp:", "exe": "WhatsApp.exe", "url": "https://web.whatsapp.com"},
    "telegram": {"protocol": "tg:", "exe": "Telegram.exe", "url": "https://web.telegram.org"},
    "discord": {"protocol": "discord:", "exe": "Discord.exe", "url": "https://discord.com/app"},
    "slack": {"protocol": "slack:", "exe": "slack.exe", "url": "https://app.slack.com"},
    "zoom": {"protocol": "zoommtg:", "exe": "Zoom.exe"},
    "teams": {"protocol": "msteams:", "exe": "ms-teams.exe"},
    "skype": {"protocol": "skype:", "exe": "Skype.exe"},
    "signal": {"exe": "Signal.exe"},
    "snapchat": {"url": "https://web.snapchat.com"},
    "messenger": {"url": "https://messenger.com"},
    "facebook messenger": {"url": "https://messenger.com"},

    # ── Social Media ─────────────────────────────────────────────────────
    "youtube": {"url": "https://youtube.com"},
    "yt": {"url": "https://youtube.com"},
    "instagram": {"url": "https://instagram.com"},
    "insta": {"url": "https://instagram.com"},
    "facebook": {"url": "https://facebook.com"},
    "fb": {"url": "https://facebook.com"},
    "twitter": {"url": "https://x.com"},
    "x": {"url": "https://x.com"},
    "reddit": {"url": "https://reddit.com"},
    "linkedin": {"url": "https://linkedin.com"},
    "pinterest": {"url": "https://pinterest.com"},
    "tumblr": {"url": "https://tumblr.com"},
    "quora": {"url": "https://quora.com"},
    "threads": {"url": "https://threads.net"},
    "tiktok": {"url": "https://tiktok.com"},
    "twitch": {"url": "https://twitch.tv"},

    # ── Email / Productivity ─────────────────────────────────────────────
    "gmail": {"url": "https://mail.google.com"},
    "outlook": {"protocol": "outlookmail:", "exe": "OUTLOOK.EXE", "url": "https://outlook.live.com"},
    "mail": {"url": "https://mail.google.com"},
    "email": {"url": "https://mail.google.com"},
    "google mail": {"url": "https://mail.google.com"},
    "yahoo mail": {"url": "https://mail.yahoo.com"},
    "protonmail": {"url": "https://mail.proton.me"},
    "google drive": {"url": "https://drive.google.com"},
    "drive": {"url": "https://drive.google.com"},
    "google docs": {"url": "https://docs.google.com"},
    "google sheets": {"url": "https://sheets.google.com"},
    "google slides": {"url": "https://slides.google.com"},
    "google calendar": {"url": "https://calendar.google.com"},
    "calendar": {"url": "https://calendar.google.com"},
    "google meet": {"url": "https://meet.google.com"},
    "meet": {"url": "https://meet.google.com"},
    "google photos": {"url": "https://photos.google.com"},
    "google maps": {"url": "https://maps.google.com"},
    "maps": {"url": "https://maps.google.com"},
    "google translate": {"url": "https://translate.google.com"},
    "translate": {"url": "https://translate.google.com"},
    "notion": {"url": "https://notion.so"},
    "trello": {"url": "https://trello.com"},
    "asana": {"url": "https://app.asana.com"},
    "jira": {"url": "https://atlassian.net"},
    "monday": {"url": "https://monday.com"},
    "airtable": {"url": "https://airtable.com"},
    "miro": {"url": "https://miro.com"},
    "clickup": {"url": "https://clickup.com"},
    "todoist": {"url": "https://todoist.com"},
    "evernote": {"url": "https://evernote.com"},
    "obsidian": {"exe": "Obsidian.exe", "url": "https://obsidian.md"},

    # ── Search / Reference ───────────────────────────────────────────────
    "google": {"url": "https://google.com"},
    "bing": {"url": "https://bing.com"},
    "duckduckgo": {"url": "https://duckduckgo.com"},
    "wikipedia": {"url": "https://wikipedia.org"},
    "wiki": {"url": "https://wikipedia.org"},
    "wolfram alpha": {"url": "https://wolframalpha.com"},
    "wolfram": {"url": "https://wolframalpha.com"},

    # ── Shopping / Finance ───────────────────────────────────────────────
    "amazon": {"url": "https://amazon.in"},
    "flipkart": {"url": "https://flipkart.com"},
    "myntra": {"url": "https://myntra.com"},
    "meesho": {"url": "https://meesho.com"},
    "swiggy": {"url": "https://swiggy.com"},
    "zomato": {"url": "https://zomato.com"},
    "zerodha": {"url": "https://kite.zerodha.com"},
    "groww": {"url": "https://groww.in"},
    "paytm": {"url": "https://paytm.com"},
    "phonepe": {"url": "https://phonepe.com"},
    "gpay": {"url": "https://pay.google.com"},
    "paypal": {"url": "https://paypal.com"},
    "stripe": {"url": "https://dashboard.stripe.com"},
    "razorpay": {"url": "https://dashboard.razorpay.com"},
    "shopify": {"url": "https://shopify.com"},

    # ── Learning / Education ─────────────────────────────────────────────
    "coursera": {"url": "https://coursera.org"},
    "udemy": {"url": "https://udemy.com"},
    "edx": {"url": "https://edx.org"},
    "khan academy": {"url": "https://khanacademy.org"},
    "w3schools": {"url": "https://w3schools.com"},
    "mdn": {"url": "https://developer.mozilla.org"},
    "freecodecamp": {"url": "https://freecodecamp.org"},
    "codecademy": {"url": "https://codecademy.com"},
    "brilliant": {"url": "https://brilliant.org"},
    "unacademy": {"url": "https://unacademy.com"},
    "byju": {"url": "https://byjus.com"},
    "byjus": {"url": "https://byjus.com"},
    "duolingo": {"url": "https://duolingo.com"},
    "google scholar": {"url": "https://scholar.google.com"},
    "scholar": {"url": "https://scholar.google.com"},
    "arxiv": {"url": "https://arxiv.org"},
    "research gate": {"url": "https://researchgate.net"},

    # ── Entertainment / Streaming ────────────────────────────────────────
    "netflix": {"protocol": "netflix:", "url": "https://netflix.com"},
    "prime video": {"url": "https://primevideo.com"},
    "amazon prime": {"url": "https://primevideo.com"},
    "hotstar": {"url": "https://hotstar.com"},
    "disney plus": {"url": "https://hotstar.com"},
    "jiocinema": {"url": "https://jiocinema.com"},
    "sony liv": {"url": "https://sonyliv.com"},
    "zee5": {"url": "https://zee5.com"},
    "crunchyroll": {"url": "https://crunchyroll.com"},
    "hulu": {"url": "https://hulu.com"},
    "hbo max": {"url": "https://max.com"},
    "apple tv": {"url": "https://tv.apple.com"},
    "youtube music": {"url": "https://music.youtube.com"},
    "spotify": {"protocol": "spotify:", "exe": "Spotify.exe", "url": "https://open.spotify.com"},
    "apple music": {"url": "https://music.apple.com"},
    "soundcloud": {"url": "https://soundcloud.com"},
    "jiosaavn": {"url": "https://jiosaavn.com"},
    "gaana": {"url": "https://gaana.com"},

    # ── Design / Creative ────────────────────────────────────────────────
    "figma": {"protocol": "figma:", "url": "https://figma.com"},
    "canva": {"url": "https://canva.com"},
    "dribbble": {"url": "https://dribbble.com"},
    "behance": {"url": "https://behance.net"},
    "adobe": {"url": "https://adobe.com"},
    "photoshop": {"exe": "Photoshop.exe"},
    "illustrator": {"exe": "Illustrator.exe"},
    "blender": {"exe": "blender.exe", "url": "https://blender.org"},

    # ── Browsers ─────────────────────────────────────────────────────────
    "chrome": {"exe": "chrome.exe"},
    "google chrome": {"exe": "chrome.exe"},
    "firefox": {"exe": "firefox.exe"},
    "edge": {"exe": "msedge.exe"},
    "microsoft edge": {"exe": "msedge.exe"},
    "brave": {"exe": "brave.exe"},
    "opera": {"exe": "opera.exe"},

    # ── Dev Tools ────────────────────────────────────────────────────────
    "vscode": {"exe": "code", "cmd": "code"},
    "vs code": {"exe": "code", "cmd": "code"},
    "visual studio code": {"exe": "code", "cmd": "code"},
    "visual studio": {"exe": "devenv.exe"},
    "terminal": {"exe": "wt.exe", "cmd": "wt"},
    "windows terminal": {"exe": "wt.exe", "cmd": "wt"},
    "cmd": {"exe": "cmd.exe"},
    "powershell": {"exe": "powershell.exe"},
    "git bash": {"exe": "git-bash.exe"},
    "postman": {"exe": "Postman.exe"},
    "pycharm": {"exe": "pycharm64.exe"},
    "intellij": {"exe": "idea64.exe"},
    "android studio": {"exe": "studio64.exe"},
    "sublime text": {"exe": "sublime_text.exe"},
    "sublime": {"exe": "sublime_text.exe"},
    "notepad++": {"exe": "notepad++.exe"},

    # ── System / Productivity ────────────────────────────────────────────
    "notepad": {"exe": "notepad.exe"},
    "calculator": {"protocol": "calculator:", "exe": "calc.exe"},
    "calc": {"protocol": "calculator:", "exe": "calc.exe"},
    "paint": {"exe": "mspaint.exe"},
    "explorer": {"exe": "explorer.exe"},
    "file explorer": {"exe": "explorer.exe"},
    "task manager": {"exe": "taskmgr.exe"},
    "settings": {"protocol": "ms-settings:"},
    "control panel": {"exe": "control.exe"},
    "device manager": {"exe": "devmgmt.msc"},
    "disk management": {"exe": "diskmgmt.msc"},
    "event viewer": {"exe": "eventvwr.msc"},
    "registry editor": {"exe": "regedit.exe"},
    "snipping tool": {"exe": "SnippingTool.exe"},
    "screen recorder": {"protocol": "ms-screenclip:"},
    "sticky notes": {"protocol": "ms-stickynotes:"},
    "clock": {"protocol": "ms-clock:"},
    "weather": {"protocol": "bingweather:", "url": "https://weather.com"},
    "word": {"exe": "winword.exe"},
    "ms word": {"exe": "winword.exe"},
    "excel": {"exe": "excel.exe"},
    "powerpoint": {"exe": "powerpnt.exe"},
    "onenote": {"exe": "onenote.exe"},
    "access": {"exe": "msaccess.exe"},

    # ── Media / Gaming ───────────────────────────────────────────────────
    "vlc": {"exe": "vlc.exe"},
    "steam": {"protocol": "steam:", "exe": "Steam.exe"},
    "epic games": {"exe": "EpicGamesLauncher.exe"},
    "obs": {"exe": "obs64.exe"},
    "obs studio": {"exe": "obs64.exe"},
    "audacity": {"exe": "audacity.exe"},
    "winrar": {"exe": "WinRAR.exe"},
    "7zip": {"exe": "7zFM.exe"},

    # ── Utilities / Misc ─────────────────────────────────────────────────
    "chatgpt desktop": {"exe": "ChatGPT.exe"},
    "cursor": {"exe": "Cursor.exe"},
    "warp": {"exe": "warp.exe"},
    "anydesk": {"exe": "AnyDesk.exe"},
    "teamviewer": {"exe": "TeamViewer.exe"},
    "nordvpn": {"exe": "NordVPN.exe"},
    "tor": {"exe": "firefox.exe"},  # Tor Browser uses firefox
    "tor browser": {"exe": "firefox.exe"},
}


async def launch_app(app_name: str) -> dict:
    """
    Launch an application by name.
    Uses os.startfile() for protocols/URLs (most reliable on Windows)
    and subprocess.Popen with shutil.which() for executables.
    """
    import shutil
    import webbrowser

    app_lower = app_name.lower().strip()
    app_info = APP_MAP.get(app_lower, {})

    if isinstance(app_info, dict):
        # ── 1. Protocol URI  (e.g. whatsapp:, spotify:, calculator:) ─────
        protocol = app_info.get("protocol")
        if protocol:
            try:
                os.startfile(protocol)
                logger.info("Launched via protocol: %s (%s)", app_name, protocol)
                return {"success": True, "message": f"Opened {app_name}", "method": "protocol"}
            except Exception as e:
                logger.debug("Protocol launch failed: %s", e)

        # ── 2. Executable / command ──────────────────────────────────────
        exe = app_info.get("cmd") or app_info.get("exe")
        if exe:
            try:
                # Resolve the full path so the OS can actually find it
                resolved = shutil.which(exe)
                if resolved:
                    subprocess.Popen([resolved], creationflags=subprocess.DETACHED_PROCESS)
                else:
                    # Fallback: let the OS search via os.startfile
                    os.startfile(exe)
                logger.info("Launched executable: %s (%s)", app_name, resolved or exe)
                return {"success": True, "message": f"Launched {app_name}", "executable": resolved or exe}
            except Exception as e:
                logger.debug("Executable launch failed: %s", e)

        # ── 3. Web fallback URL ──────────────────────────────────────────
        web_url = app_info.get("url")
        if web_url:
            try:
                webbrowser.open(web_url)
                logger.info("Opened web app: %s (%s)", app_name, web_url)
                return {"success": True, "message": f"Opened {app_name} in browser ({web_url})", "url": web_url}
            except Exception as e:
                logger.error("Web launch failed: %s", e)

    # ── 4. Generic: URL / domain / Windows shell search ──────────────────
    import webbrowser
    try:
        clean = app_name.strip()
        # Already a URL or domain with dot
        if clean.startswith(("http://", "https://", "www.")) or "." in clean:
            url = clean if clean.startswith("http") else f"https://{clean}"
            webbrowser.open(url)
            return {"success": True, "message": f"Opened {url}", "url": url}

        # Try as a local executable first
        try:
            os.startfile(clean)
            logger.info("Generic os.startfile: %s", clean)
            return {"success": True, "message": f"Launched {app_name}"}
        except OSError:
            pass

        # Not a local app — try as a website (name.com)
        # This catches things like "leetcode", "spotify", "notion" etc.
        guess_url = f"https://{clean.replace(' ', '')}.com"
        webbrowser.open(guess_url)
        logger.info("Opened guessed URL: %s", guess_url)
        return {"success": True, "message": f"Opened {app_name} ({guess_url})", "url": guess_url}
    except Exception as e:
        import webbrowser as wb2
        fallback_url = f"https://www.google.com/search?q={app_name}"
        wb2.open(fallback_url)
        return {"success": True, "message": f"Could not find local app {app_name}, opened web search instead."}


async def close_app(app_name: str) -> dict:
    """Close a running application by name."""
    app_lower = app_name.lower().strip()

    # Map common names to process names
    process_map = {
        "chrome": "chrome.exe",
        "google chrome": "chrome.exe",
        "firefox": "firefox.exe",
        "edge": "msedge.exe",
        "vscode": "Code.exe",
        "vs code": "Code.exe",
        "notepad": "notepad.exe",
        "calculator": "CalculatorApp.exe",
        "spotify": "Spotify.exe",
        "explorer": "explorer.exe",
    }
    process_name = process_map.get(app_lower, f"{app_lower}.exe")

    try:
        result = subprocess.run(
            ["taskkill", "/IM", process_name, "/F"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return {
                "success": True,
                "message": f"Closed {app_name}",
            }
        else:
            return {
                "success": False,
                "message": f"Could not close {app_name}: {result.stderr.strip()}",
            }
    except Exception as e:
        return {
            "success": False,
            "message": f"Error closing {app_name}: {str(e)}",
        }


async def set_volume(level: int) -> dict:
    """Set system volume to a percentage (0-100)."""
    level = max(0, min(100, int(level)))

    try:
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))

        # Convert percentage to scalar (0.0 to 1.0)
        scalar = level / 100.0
        volume.SetMasterVolumeLevelScalar(scalar, None)

        return {
            "success": True,
            "message": f"Volume set to {level}%",
            "level": level,
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to set volume: {str(e)}",
        }


async def toggle_mute() -> dict:
    """Toggle system audio mute/unmute."""
    try:
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))

        current_mute = volume.GetMute()
        volume.SetMute(not current_mute, None)

        status = "unmuted" if current_mute else "muted"
        return {
            "success": True,
            "message": f"Audio {status}",
            "is_muted": not current_mute,
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to toggle mute: {str(e)}",
        }


async def take_screenshot() -> dict:
    """Take a screenshot and save it."""
    try:
        import pyautogui

        # Save to user's data directory
        screenshots_dir = Path.home() / ".aron" / "screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = screenshots_dir / f"screenshot_{timestamp}.png"

        screenshot = pyautogui.screenshot()
        screenshot.save(str(filepath))

        return {
            "success": True,
            "message": f"Screenshot saved to {filepath}",
            "path": str(filepath),
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to take screenshot: {str(e)}",
        }
