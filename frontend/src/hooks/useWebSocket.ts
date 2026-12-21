import { useState, useEffect, useRef, useCallback } from 'react';
import type { WsMessage, WsResponse } from '../lib/types';

type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'error';

interface UseWebSocketReturn {
  status: ConnectionStatus;
  sendMessage: (msg: WsMessage) => void;
  lastResponse: WsResponse | null;
  reconnect: () => void;
}

/**
 * `authToken` is required to connect at all — the backend rejects any
 * WebSocket upgrade that doesn't present it (see api/ws_auth.py). It's
 * read from a local-only file that only the native Tauri shell can access
 * (see lib/wsAuth.ts), so a web page cannot obtain it even if it somehow
 * reached this same origin.
 */
export function useWebSocket(url: string, authToken: string | null): UseWebSocketReturn {
  const [status, setStatus] = useState<ConnectionStatus>('disconnected');
  const [lastResponse, setLastResponse] = useState<WsResponse | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<number | null>(null);
  const urlRef = useRef(url);
  const tokenRef = useRef(authToken);

  urlRef.current = url;
  tokenRef.current = authToken;

  const connect = useCallback(() => {
    if (!tokenRef.current) {
      // Don't attempt to connect until we actually have a token — an
      // unauthenticated attempt is just a guaranteed 4401 close.
      return;
    }
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    setStatus('connecting');
    const authedUrl = `${urlRef.current}/ws?auth=${encodeURIComponent(tokenRef.current)}`;
    const ws = new WebSocket(authedUrl);

    ws.onopen = () => {
      setStatus('connected');
      console.log('[WS] Connected to Aron backend');
    };

    ws.onmessage = (event) => {
      try {
        const data: WsResponse = JSON.parse(event.data);
        setLastResponse(data);
      } catch (e) {
        console.error('[WS] Failed to parse message:', e);
      }
    };

    ws.onclose = (event) => {
      setStatus('disconnected');
      if (event.code === 4401) {
        console.error('[WS] Rejected — invalid or missing auth token. Not auto-reconnecting.');
        return;
      }
      console.log('[WS] Disconnected. Reconnecting in 3s...');
      reconnectTimeoutRef.current = window.setTimeout(() => {
        connect();
      }, 3000);
    };

    ws.onerror = (error) => {
      console.error('[WS] Error:', error);
    };

    wsRef.current = ws;
  }, []);

  const sendMessage = useCallback((msg: WsMessage) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg));
    } else {
      console.warn('[WS] Cannot send — not connected');
    }
  }, []);

  const reconnect = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
    }
    wsRef.current?.close();
    connect();
  }, [connect]);

  useEffect(() => {
    connect();
    return () => {
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
      wsRef.current?.close();
    };
  }, [connect, authToken]);

  return { status, sendMessage, lastResponse, reconnect };
}
