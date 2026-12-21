"""
Web Search plugin handler.

Actions: search_web, open_url
Uses: webbrowser (stdlib), urllib
"""

import logging
import urllib.parse
import webbrowser

logger = logging.getLogger(__name__)


async def search_web(query: str) -> dict:
    """Open a web search in the default browser."""
    if not query.strip():
        return {"success": False, "message": "No search query provided."}

    encoded = urllib.parse.quote_plus(query.strip())
    url = f"https://www.google.com/search?q={encoded}"

    try:
        webbrowser.open(url)
        logger.info("Web search: %s", query)
        return {
            "success": True,
            "message": f"Searching the web for: {query}",
            "url": url,
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to open browser: {str(e)}",
        }


async def open_url(url: str) -> dict:
    """Open a URL in the default browser."""
    url = url.strip()
    if not url:
        return {"success": False, "message": "No URL provided."}

    # Add https:// if no scheme
    if not url.startswith(("http://", "https://", "file://")):
        url = f"https://{url}"

    try:
        webbrowser.open(url)
        logger.info("Opened URL: %s", url)
        return {
            "success": True,
            "message": f"Opened {url}",
            "url": url,
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to open URL: {str(e)}",
        }
