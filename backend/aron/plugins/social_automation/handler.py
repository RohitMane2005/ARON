"""
Social & Media Automation plugin handler.

Actions:
  - send_whatsapp_message: Send WhatsApp messages via protocol / web URL
  - post_linkedin: Compose and post to LinkedIn
  - post_twitter_x: Compose and post to X / Twitter
  - post_instagram: Open Instagram creation flow with copied caption
  - post_reddit: Compose and post to Reddit
  - search_youtube: Search YouTube for video title and open/play
  - open_instagram: Open Instagram user profile, tag, or feed
  - open_chatgpt_prompt: Launch ChatGPT with pre-loaded prompt
"""

import logging
import re
import subprocess
import urllib.parse
import webbrowser

logger = logging.getLogger(__name__)


def _copy_to_clipboard(text: str) -> bool:
    """Helper to copy text to clipboard for zero-friction pasting."""
    try:
        import pyperclip
        pyperclip.copy(text)
        return True
    except Exception:
        try:
            p = subprocess.Popen("clip", stdin=subprocess.PIPE, shell=True)
            p.communicate(input=text.encode("utf-8"))
            return True
        except Exception:
            return False


async def send_whatsapp_message(message: str, phone_number: str = "") -> dict:
    """
    Send or compose a WhatsApp message.
    Uses WhatsApp Web / Desktop API with URL encoding and clipboard backup.
    """
    if not message.strip():
        return {"success": False, "message": "No message provided."}

    encoded_msg = urllib.parse.quote(message.strip())
    clean_phone = re.sub(r"[^\d]", "", phone_number) if phone_number else ""
    _copy_to_clipboard(message.strip())

    try:
        if clean_phone:
            url = f"https://web.whatsapp.com/send?phone={clean_phone}&text={encoded_msg}"
            protocol = f"whatsapp://send?phone={clean_phone}&text={encoded_msg}"
        else:
            url = f"https://web.whatsapp.com/send?text={encoded_msg}"
            protocol = f"whatsapp://send?text={encoded_msg}"

        # Try native desktop app first
        try:
            subprocess.Popen(f'start "" "{protocol}"', shell=True)
            logger.info("Opened WhatsApp native app with message")
        except Exception:
            pass

        # Also open web fallback
        webbrowser.open(url)
        logger.info("Opened WhatsApp chat: %s", clean_phone or "new chat")

        return {
            "success": True,
            "message": f"WhatsApp opened with drafted message (and copied to clipboard): '{message[:50]}...'",
            "phone": clean_phone or "selected contact",
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open WhatsApp: {str(e)}"}


async def post_linkedin(content: str, hashtags: str = "") -> dict:
    """
    Compose and create a post for LinkedIn.
    Prepares post text with hashtags, copies full formatted content to clipboard,
    and launches LinkedIn composer.
    """
    if not content.strip():
        return {"success": False, "message": "No post content provided for LinkedIn."}

    full_text = content.strip()
    if hashtags.strip():
        tags = hashtags.strip()
        if not tags.startswith("#"):
            tags = " ".join(f"#{t.strip().lstrip('#')}" for t in tags.replace(",", " ").split() if t.strip())
        full_text = f"{full_text}\n\n{tags}"

    _copy_to_clipboard(full_text)
    encoded = urllib.parse.quote(full_text)
    
    # LinkedIn post composer URL
    url = f"https://www.linkedin.com/feed/?shareActive=true&text={encoded}"

    try:
        webbrowser.open(url)
        logger.info("Opened LinkedIn composer with drafted post")
        return {
            "success": True,
            "message": f"Opened LinkedIn post composer. Full post text and hashtags copied to your clipboard ready to publish!",
            "preview": full_text[:120] + ("..." if len(full_text) > 120 else ""),
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open LinkedIn: {str(e)}"}


async def post_twitter_x(text: str, hashtags: str = "") -> dict:
    """
    Compose a tweet or thread on X (Twitter).
    """
    if not text.strip():
        return {"success": False, "message": "No tweet text provided."}

    tweet_body = text.strip()
    _copy_to_clipboard(tweet_body)

    tag_list = ""
    if hashtags.strip():
        clean_tags = [t.strip().lstrip("#") for t in hashtags.replace(",", " ").split() if t.strip()]
        tag_list = ",".join(clean_tags)

    params = {"text": tweet_body}
    if tag_list:
        params["hashtags"] = tag_list

    query = urllib.parse.urlencode(params)
    url = f"https://twitter.com/intent/tweet?{query}"

    try:
        webbrowser.open(url)
        logger.info("Opened X/Twitter tweet composer")
        return {
            "success": True,
            "message": f"Opened X/Twitter composer with tweet pre-filled (and copied to clipboard): '{tweet_body[:60]}...'",
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open X/Twitter: {str(e)}"}


async def post_instagram(caption: str = "", hashtags: str = "") -> dict:
    """
    Open Instagram creation workflow (Reels / Posts) and copy formatted caption to clipboard.
    """
    full_caption = caption.strip()
    if hashtags.strip():
        tags = hashtags.strip()
        if not tags.startswith("#"):
            tags = " ".join(f"#{t.strip().lstrip('#')}" for t in tags.replace(",", " ").split() if t.strip())
        full_caption = f"{full_caption}\n\n{tags}" if full_caption else tags

    if full_caption:
        _copy_to_clipboard(full_caption)

    # Instagram create modal direct URL
    url = "https://www.instagram.com/create/select/"

    try:
        webbrowser.open(url)
        logger.info("Opened Instagram creation interface")
        return {
            "success": True,
            "message": "Opened Instagram upload modal. Caption and hashtags copied to clipboard for instant pasting!",
            "caption_copied": bool(full_caption),
            "preview": full_caption[:100] + ("..." if len(full_caption) > 100 else ""),
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open Instagram: {str(e)}"}


async def post_reddit(subreddit: str, title: str, body: str = "") -> dict:
    """
    Draft and open a Reddit submission.
    """
    if not subreddit.strip() or not title.strip():
        return {"success": False, "message": "Subreddit and title are required for Reddit posts."}

    sub = subreddit.strip().lstrip("r/")
    params = {
        "title": title.strip(),
    }
    if body.strip():
        params["text"] = body.strip()
        _copy_to_clipboard(f"{title.strip()}\n\n{body.strip()}")

    query = urllib.parse.urlencode(params)
    url = f"https://www.reddit.com/r/{urllib.parse.quote(sub)}/submit?{query}"

    try:
        webbrowser.open(url)
        logger.info("Opened Reddit submission for r/%s", sub)
        return {
            "success": True,
            "message": f"Opened Reddit submission for r/{sub} with title '{title[:50]}...'",
            "subreddit": sub,
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open Reddit: {str(e)}"}


async def search_youtube(query: str) -> dict:
    """
    Search YouTube for a video title or song name.
    """
    if not query.strip():
        return {"success": False, "message": "No YouTube search query provided."}

    encoded = urllib.parse.quote_plus(query.strip())
    url = f"https://www.youtube.com/results?search_query={encoded}"

    try:
        webbrowser.open(url)
        logger.info("Opened YouTube search: %s", query)
        return {
            "success": True,
            "message": f"Searching YouTube for: {query}",
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to search YouTube: {str(e)}"}


async def open_instagram(target: str = "") -> dict:
    """
    Open Instagram or view a specific user profile or tag.
    """
    target = target.strip().lstrip("@")
    if target:
        url = f"https://www.instagram.com/{urllib.parse.quote(target)}/"
    else:
        url = "https://www.instagram.com"

    try:
        webbrowser.open(url)
        logger.info("Opened Instagram: %s", target or "home")
        return {
            "success": True,
            "message": f"Opened Instagram: {target or 'Feed'}",
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open Instagram: {str(e)}"}


async def open_chatgpt_prompt(prompt: str) -> dict:
    """
    Open ChatGPT with a prompt pre-filled.
    """
    if not prompt.strip():
        url = "https://chatgpt.com"
    else:
        encoded = urllib.parse.quote_plus(prompt.strip())
        url = f"https://chatgpt.com/?q={encoded}"

    try:
        webbrowser.open(url)
        logger.info("Opened ChatGPT with prompt")
        return {
            "success": True,
            "message": f"Opened ChatGPT with prompt: '{prompt[:60]}...'",
            "url": url,
        }
    except Exception as e:
        return {"success": False, "message": f"Failed to open ChatGPT: {str(e)}"}
