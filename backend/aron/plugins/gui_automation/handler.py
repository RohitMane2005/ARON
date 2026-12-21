"""
GUI & Keyboard Automation plugin handler.

Actions:
  - type_text: Types text into active input / window via pyautogui or clipboard paste
  - press_hotkey: Presses keyboard shortcut (ctrl+s, enter, etc.)
  - click_screen: Moves mouse and clicks coordinates
"""

import asyncio
import logging
import time

logger = logging.getLogger(__name__)


async def type_text(text: str, press_enter: bool = False) -> dict:
    """
    Type text into the currently focused window or field.
    Uses clipboard paste for unicode/emojis and fast insertion.
    """
    if not text:
        return {"success": False, "message": "No text provided."}

    try:
        import pyautogui
        import pyperclip

        # Small delay to ensure target window is active
        await asyncio.sleep(0.3)

        # Copy to clipboard and paste for instant and unicode-safe typing
        original_clip = ""
        try:
            original_clip = pyperclip.paste()
        except Exception:
            pass

        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")

        if press_enter:
            await asyncio.sleep(0.2)
            pyautogui.press("enter")

        logger.info("Typed text: '%s...' (enter=%s)", text[:40], press_enter)
        return {
            "success": True,
            "message": f"Typed: '{text[:60]}...'" + (" and pressed Enter" if press_enter else ""),
            "length": len(text),
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to type text: {str(e)}"}


async def press_hotkey(keys: str) -> dict:
    """
    Press a keyboard shortcut (e.g. 'ctrl+s', 'enter', 'alt+tab', 'ctrl+enter').
    """
    if not keys.strip():
        return {"success": False, "message": "No key combination specified."}

    try:
        import pyautogui

        key_list = [k.strip().lower() for k in keys.replace("+", " ").split()]

        await asyncio.sleep(0.2)
        if len(key_list) == 1:
            pyautogui.press(key_list[0])
        else:
            pyautogui.hotkey(*key_list)

        logger.info("Pressed hotkey: %s", keys)
        return {
            "success": True,
            "message": f"Pressed keys: {keys}",
            "keys": key_list,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to press hotkey: {str(e)}"}


async def click_screen(x: int, y: int) -> dict:
    """
    Click at specific coordinates on screen.
    """
    try:
        import pyautogui
        pyautogui.click(x, y)
        logger.info("Clicked screen at (%d, %d)", x, y)
        return {
            "success": True,
            "message": f"Clicked at ({x}, {y})",
            "x": x,
            "y": y,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to click screen: {str(e)}"}
