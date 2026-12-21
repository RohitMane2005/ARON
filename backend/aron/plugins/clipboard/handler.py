"""
Clipboard plugin handler.

Actions: read_clipboard, write_clipboard
Uses: pyperclip
"""

import pyperclip


async def read_clipboard() -> dict:
    """Read the current clipboard contents."""
    try:
        content = pyperclip.paste()
        if not content:
            return {
                "success": True,
                "message": "Clipboard is empty",
                "content": "",
            }

        # Truncate very long clipboard content
        display = content[:2000] + ("..." if len(content) > 2000 else "")
        return {
            "success": True,
            "message": f"Clipboard contains {len(content)} characters",
            "content": display,
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to read clipboard: {str(e)}",
        }


async def write_clipboard(text: str) -> dict:
    """Copy text to the clipboard."""
    try:
        pyperclip.copy(text)
        return {
            "success": True,
            "message": f"Copied {len(text)} characters to clipboard",
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to write to clipboard: {str(e)}",
        }
