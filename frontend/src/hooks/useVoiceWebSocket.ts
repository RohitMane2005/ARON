import { useState, useEffect, useRef, useCallback } from 'react';
import type { WsResponse } from '../lib/types';
import { playAudioBase64 } from '../lib/audio';

type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'error';

interface UseVoiceWSReturn {
  voiceStatus: ConnectionStatus;
  startVoice: () => void;
  stopVoice: () => void;
  cancelVoice: () => void;
  lastVoiceEvent: WsResponse | null;
}

/**
 * Hook for the /ws/voice WebSocket endpoint.
 * Handles voice input/output lifecycle.
 */
export function useVoiceWebSocket(baseUrl: string, authToken: string | null): UseVoiceWSReturn {
  const [voiceStatus, setVoiceStatus] = useState<ConnectionStatus>('disconnected');
  const [lastVoiceEvent, setLastVoiceEvent] = useState<WsResponse | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const urlRef = useRef(baseUrl);
  const tokenRef = useRef(authToken);
  urlRef.current = baseUrl;
  tokenRef.current = authToken;

  const ensureConnected = useCallback((): Promise<WebSocket> => {
    return new Promise((resolve, reject) => {
      if (!tokenRef.current) {
        reject(new Error('No auth token yet'));
        return;
      }
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        resolve(wsRef.current);
        return;
      }

      if (wsRef.current) {
        try { wsRef.current.close(); } catch {}
      }

      setVoiceStatus('connecting');
      const voiceUrl = urlRef.current.replace(/\/ws$/, '') + '/ws/voice?auth=' + encodeURIComponent(tokenRef.current);
      const ws = new WebSocket(voiceUrl);

      ws.onopen = () => {
        setVoiceStatus('connected');
        console.log('[Voice WS] Connected');
        resolve(ws);
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          setLastVoiceEvent(data);

          // Auto-play TTS audio if received
          if (data.type === 'tts_audio' && data.data) {
            playAudioBase64(data.data, data.format || 'mp3');
          }
        } catch (e) {
          console.error('[Voice WS] Parse error:', e);
        }
      };

      ws.onclose = () => {
        setVoiceStatus('disconnected');
        wsRef.current = null;
      };

      ws.onerror = () => {
        setVoiceStatus('error');
        reject(new Error('Voice WebSocket connection failed'));
      };

      wsRef.current = ws;
    });
  }, []);

  const startVoice = useCallback(async () => {
    try {
      const ws = await ensureConnected();
      ws.send(JSON.stringify({ type: 'voice_start' }));
    } catch (e) {
      console.error('[Voice WS] Start failed:', e);
    }
  }, [ensureConnected]);

  const stopVoice = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'voice_stop' }));
    }
  }, []);

  const cancelVoice = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'voice_cancel' }));
    }
  }, []);

  useEffect(() => {
    return () => {
      if (wsRef.current) {
        try { wsRef.current.close(); } catch {}
      }
    };
  }, []);

  return { voiceStatus, startVoice, stopVoice, cancelVoice, lastVoiceEvent };
}

