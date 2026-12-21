import { useState, useEffect, useCallback, useRef } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import { getWsAuthToken } from './lib/wsAuth';
import type { ChatMessage, WsResponse } from './lib/types';

const appWindow = getCurrentWebviewWindow();

// ─── Position persistence ───────────────────────────────────────
const POS_KEY = 'aron_overlay_pos';
function loadPosition(): { x: number; y: number } | null {
  try {
    const raw = localStorage.getItem(POS_KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore */ }
  return null;
}
function savePosition(x: number, y: number) {
  localStorage.setItem(POS_KEY, JSON.stringify({ x, y }));
}

// ─── WebSocket hook (lightweight, overlay-specific) ─────────────
function useOverlayWs(url: string, token: string | null) {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<'connecting' | 'connected' | 'disconnected'>('disconnected');
  const [lastResponse, setLastResponse] = useState<WsResponse | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const connect = useCallback(() => {
    if (!token) return;
    const ws = new WebSocket(`${url}/ws?auth=${encodeURIComponent(token)}`);
    wsRef.current = ws;
    setStatus('connecting');

    ws.onopen = () => setStatus('connected');
    ws.onclose = () => {
      setStatus('disconnected');
      reconnectTimer.current = setTimeout(connect, 3000);
    };
    ws.onerror = () => ws.close();
    ws.onmessage = (ev) => {
      try {
        setLastResponse(JSON.parse(ev.data));
      } catch { /* ignore */ }
    };
  }, [url, token]);

  useEffect(() => {
    connect();
    return () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  const send = useCallback((data: Record<string, unknown>) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(data));
    }
  }, []);

  return { status, send, lastResponse };
}

// ═════════════════════════════════════════════════════════════════
// OverlayApp
// ═════════════════════════════════════════════════════════════════
export function OverlayApp() {
  const [expanded, setExpanded] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sessionId, setSessionId] = useState<string | undefined>();
  const [isCapturing, setIsCapturing] = useState(false);
  const [capturedImage, setCapturedImage] = useState<string | null>(null);
  const [isProtected, setIsProtected] = useState(true);
  const [isThinking, setIsThinking] = useState(false);
  const [wsToken, setWsToken] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  // Load WS auth token
  useEffect(() => {
    getWsAuthToken().then(setWsToken).catch(console.error);
  }, []);

  const { status, send, lastResponse } = useOverlayWs('ws://127.0.0.1:8420', wsToken);

  // Auto-scroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // ── Handle WebSocket responses ─────────────────────────────────
  useEffect(() => {
    if (!lastResponse) return;
    const r = lastResponse;

    if (r.type === 'response') {
      setIsThinking(false);
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: r.content,
          timestamp: new Date(),
          provider: r.provider,
          model: r.model,
        },
      ]);
      if (r.session_id) setSessionId(r.session_id);
    }
    if (r.type === 'status' && r.content === 'thinking') {
      setIsThinking(true);
    }
    if (r.type === 'error') {
      setIsThinking(false);
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: `⚠️ ${r.content}`,
          timestamp: new Date(),
        },
      ]);
    }
  }, [lastResponse]);

  // ── Listen for hotkey-triggered screen captures ────────────────
  useEffect(() => {
    const unlisten = listen<string>('screen-captured', (event) => {
      setCapturedImage(event.payload);
      setIsCapturing(false);
      // Auto-send to vision analysis
      sendVisionAnalysis(event.payload);
    });
    const unlistenErr = listen<string>('capture-error', (event) => {
      setIsCapturing(false);
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: `⚠️ Capture failed: ${event.payload}`,
          timestamp: new Date(),
        },
      ]);
    });
    return () => {
      unlisten.then((fn) => fn());
      unlistenErr.then((fn) => fn());
    };
  }, [sessionId]);

  // ── Restore window position ────────────────────────────────────
  useEffect(() => {
    const pos = loadPosition();
    if (pos) {
      import('@tauri-apps/api/dpi').then(({ PhysicalPosition }) => {
        appWindow.setPosition(new PhysicalPosition(pos.x, pos.y)).catch(() => { });
      });
    }

    // Save position periodically
    const interval = setInterval(async () => {
      try {
        const p = await appWindow.outerPosition();
        savePosition(p.x, p.y);
      } catch { /* ignore */ }
    }, 5000);

    return () => clearInterval(interval);
  }, []);

  // ── Send text message ──────────────────────────────────────────
  const handleSend = useCallback(() => {
    const text = input.trim();
    if (!text) return;

    setMessages((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        role: 'user',
        content: text,
        timestamp: new Date(),
      },
    ]);
    setInput('');
    setIsThinking(true);
    send({ type: 'message', content: text, session_id: sessionId });
  }, [input, send, sessionId]);

  // ── Capture screen (button click) ──────────────────────────────
  const handleCapture = useCallback(async () => {
    setIsCapturing(true);
    try {
      const b64: string = await invoke('capture_screen');
      setCapturedImage(b64);
      setIsCapturing(false);
      sendVisionAnalysis(b64);
    } catch (err) {
      setIsCapturing(false);
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: `⚠️ Capture failed: ${err}`,
          timestamp: new Date(),
        },
      ]);
    }
  }, [sessionId]);

  // ── Send captured image to vision AI ───────────────────────────
  const sendVisionAnalysis = useCallback(
    (imageB64: string) => {
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'user',
          content: '📸 [Screen captured — analyzing...]',
          timestamp: new Date(),
        },
      ]);
      setIsThinking(true);
      send({
        type: 'vision_analyze',
        image: imageB64,
        prompt:
          'Analyze what is currently on my screen. Describe what you see and provide context-aware suggestions for what I might want to do next.',
        session_id: sessionId,
      });
    },
    [send, sessionId],
  );

  // ── Toggle capture protection ──────────────────────────────────
  const handleToggleProtection = useCallback(async () => {
    const next = !isProtected;
    try {
      await invoke('set_capture_protection', { enabled: next });
      setIsProtected(next);
    } catch (err) {
      console.error('Failed to toggle protection:', err);
    }
  }, [isProtected]);

  // ── Close overlay ──────────────────────────────────────────────
  const handleClose = useCallback(async () => {
    try {
      const p = await appWindow.outerPosition();
      savePosition(p.x, p.y);
    } catch { /* ignore */ }
    appWindow.hide();
  }, []);

  // ── Start dragging ─────────────────────────────────────────────
  const handleDragStart = useCallback(() => {
    appWindow.startDragging();
  }, []);

  // ── Key handler ────────────────────────────────────────────────
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        handleSend();
      }
    },
    [handleSend],
  );

  // ═══════════════════════════════════════════════════════════════
  // Render
  // ═══════════════════════════════════════════════════════════════
  if (!expanded) {
    return (
      <div className="overlay-collapsed" onClick={() => setExpanded(true)}>
        <div className="overlay-orb">
          <span className="overlay-orb-icon">A</span>
          <div className={`overlay-orb-ring ${status === 'connected' ? 'connected' : ''}`} />
        </div>
      </div>
    );
  }

  return (
    <div className="overlay-root">
      {/* ── Title Bar ───────────────────────────────────────── */}
      <div className="overlay-titlebar" onMouseDown={handleDragStart}>
        <div className="overlay-titlebar-left">
          <span className="overlay-logo">A</span>
          <span className="overlay-title">Aron</span>
          <span className={`overlay-status-dot ${status}`} />
        </div>
        <div className="overlay-titlebar-right">
          <button
            className={`overlay-btn-icon protection ${isProtected ? 'active' : ''}`}
            onClick={handleToggleProtection}
            title={isProtected ? 'Recording protection ON (overlay hidden from OBS/recorders)' : 'Recording protection OFF'}
          >
            {isProtected ? '🛡️' : '👁️'}
          </button>
          <button
            className="overlay-btn-icon"
            onClick={() => setExpanded(false)}
            title="Collapse"
          >
            ─
          </button>
          <button className="overlay-btn-icon close" onClick={handleClose} title="Close">
            ✕
          </button>
        </div>
      </div>

      {/* ── Chat Area ──────────────────────────────────────── */}
      <div className="overlay-chat">
        {messages.length === 0 && (
          <div className="overlay-empty">
            <div className="overlay-empty-icon">✦</div>
            <p>Press <kbd>Ctrl+Shift+S</kbd> to capture your screen</p>
            <p>or type a message below</p>
          </div>
        )}
        {messages.map((msg) => (
          <div key={msg.id} className={`overlay-msg ${msg.role}`}>
            <div className="overlay-msg-avatar">
              {msg.role === 'user' ? '▸' : '✦'}
            </div>
            <div className="overlay-msg-content">
              <p>{msg.content}</p>
              {msg.provider && (
                <span className="overlay-msg-meta">
                  {msg.provider} · {msg.model}
                </span>
              )}
            </div>
          </div>
        ))}
        {isThinking && (
          <div className="overlay-msg assistant">
            <div className="overlay-msg-avatar">✦</div>
            <div className="overlay-msg-content">
              <div className="overlay-thinking">
                <span />
                <span />
                <span />
              </div>
            </div>
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      {/* ── Captured preview (thumbnail) ───────────────────── */}
      {capturedImage && (
        <div className="overlay-capture-preview">
          <img
            src={`data:image/jpeg;base64,${capturedImage}`}
            alt="Captured screen"
          />
          <button
            className="overlay-capture-dismiss"
            onClick={() => setCapturedImage(null)}
          >
            ✕
          </button>
        </div>
      )}

      {/* ── Input Area ─────────────────────────────────────── */}
      <div className="overlay-input-area">
        <button
          className={`overlay-capture-btn ${isCapturing ? 'capturing' : ''}`}
          onClick={handleCapture}
          disabled={isCapturing}
          title="Capture screen (Ctrl+Shift+S)"
        >
          {isCapturing ? '⏳' : '📸'}
        </button>
        <textarea
          className="overlay-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask Aron anything..."
          rows={1}
        />
        <button
          className="overlay-send-btn"
          onClick={handleSend}
          disabled={!input.trim() || status !== 'connected'}
        >
          ↑
        </button>
      </div>
    </div>
  );
}
