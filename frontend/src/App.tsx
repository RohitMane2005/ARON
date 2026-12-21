import { useState, useEffect, useCallback, useRef } from 'react';
import { useWebSocket } from './hooks/useWebSocket';
import { useVoiceWebSocket } from './hooks/useVoiceWebSocket';
import { playAudioBase64, stopAudio } from './lib/audio';
import { getWsAuthToken } from './lib/wsAuth';

// HUD Components
import { HUDHeader } from './components/HUDHeader';
import { AICore } from './components/AICore';
import { VoiceWaveform } from './components/VoiceWaveform';
import { SystemPanel } from './components/SystemPanel';
import { ActivityPanel } from './components/ActivityPanel';
import { Transcript } from './components/Transcript';
import { CommandInput } from './components/CommandInput';
import { ConfirmationModal } from './components/ConfirmationModal';
import { SettingsPanel } from './components/SettingsPanel';
import { IntelligenceDashboard } from './components/IntelligenceDashboard';
import { OnboardingFlow } from './components/OnboardingFlow';

import type {
  AronState,
  ChatMessage,
  ConfirmRequest,
  AuditEntry,
  WsResponse,
  AppSettings,
} from './lib/types';
import { DEFAULT_SETTINGS } from './lib/types';

/* ── Settings helpers ───────────────────────────────────────── */
function loadSettings(): AppSettings {
  try {
    const saved = localStorage.getItem('aron_settings');
    if (saved) return { ...DEFAULT_SETTINGS, ...JSON.parse(saved) };
  } catch {}
  return DEFAULT_SETTINGS;
}

const PRESET_LIST = [
  'general',
  'code-assistant',
  'deep-research',
  'chat-simple',
  'system-admin',
  'file-organizer',
];

/* ── Main App ───────────────────────────────────────────────── */
function App() {
  const [aronState, setAronState] = useState<AronState>('IDLE');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | undefined>();
  const [confirmRequest, setConfirmRequest] = useState<ConfirmRequest | null>(null);
  const [auditEntries, setAuditEntries] = useState<AuditEntry[]>([]);
  const [lastProvider, setLastProvider] = useState('');
  const [lastModel, setLastModel] = useState('');
  const [currentTask, setCurrentTask] = useState('');
  const [_lastResponse, setLastResponseText] = useState('How can I help?');
  const [isListening, setIsListening] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [showIntelligence, setShowIntelligence] = useState(false);
  const [settings, setSettings] = useState<AppSettings>(loadSettings);
  const [activePreset, setActivePreset] = useState<string>(
    () => settings.activePreset || 'general'
  );
  const [showOnboarding, setShowOnboarding] = useState(
    () => !localStorage.getItem('aron_onboarded')
  );
  const stateTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [wsAuthToken, setWsAuthToken] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getWsAuthToken()
      .then((token) => {
        if (!cancelled) setWsAuthToken(token);
      })
      .catch((e) => {
        console.error('[Auth] Could not obtain WebSocket auth token:', e);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const { status, sendMessage, lastResponse: wsResponse } = useWebSocket(settings.backendUrl, wsAuthToken);
  const { startVoice, stopVoice, cancelVoice, lastVoiceEvent } = useVoiceWebSocket(settings.backendUrl, wsAuthToken);

  /* ── State helper — auto-return to IDLE ────────────────────── */
  const setAronStateWithTimeout = useCallback((newState: AronState, timeoutMs?: number) => {
    setAronState(newState);
    if (stateTimeoutRef.current) clearTimeout(stateTimeoutRef.current);
    if (timeoutMs) {
      stateTimeoutRef.current = setTimeout(() => setAronState('IDLE'), timeoutMs);
    }
  }, []);

  /* ── Update connection state ────────────────────────────────── */
  useEffect(() => {
    if (status === 'disconnected' || status === 'error') {
      setAronState('OFFLINE');
    } else if (status === 'connected' && aronState === 'OFFLINE') {
      setAronState('IDLE');
    }
  }, [status]);

  /* ── Handle WebSocket responses ─────────────────────────────── */
  useEffect(() => {
    if (!wsResponse) return;
    const response: WsResponse = wsResponse;

    switch (response.type) {
      case 'state_changed': {
        if (response.state) setAronState(response.state);
        break;
      }

      case 'stream_start': {
        // Create a new streaming assistant message
        setAronStateWithTimeout('SPEAKING', 0);
        setCurrentTask('');
        const streamMsg: ChatMessage = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: '',
          timestamp: new Date(),
          isStreaming: true,
        };
        setMessages((prev) => [...prev, streamMsg]);
        break;
      }

      case 'stream_token': {
        // Append token to the last streaming message
        setMessages((prev) => {
          if (prev.length === 0) return prev;
          const last = prev[prev.length - 1];
          if (last.role !== 'assistant' || !last.isStreaming) return prev;
          return [
            ...prev.slice(0, -1),
            { ...last, content: last.content + (response.content || '') },
          ];
        });
        break;
      }

      case 'stream_end': {
        // Finalize the streaming message with complete metadata
        setMessages((prev) => {
          if (prev.length === 0) return prev;
          const last = prev[prev.length - 1];
          if (last.role !== 'assistant' || !last.isStreaming) return prev;
          return [
            ...prev.slice(0, -1),
            {
              ...last,
              content: response.content || last.content,
              isStreaming: false,
              actions: response.actions,
              provider: response.provider,
              model: response.model,
            },
          ];
        });

        if (response.session_id) setSessionId(response.session_id);
        if (response.provider) setLastProvider(response.provider);
        if (response.model) setLastModel(response.model);

        // Build audit entries
        if (response.actions?.length) {
          const entries: AuditEntry[] = response.actions
            .filter((a) => a.status === 'success' || a.status === 'error')
            .map((a, i) => ({
              id: Date.now() + i,
              plugin_name: a.plugin_name ?? 'unknown',
              action_name: a.action_name ?? 'unknown',
              parameters: a.parameters ?? {},
              result: a.result,
              risk_tier: a.risk_tier,
              status: a.status,
              created_at: new Date().toISOString(),
            }));
          setAuditEntries((prev) => [...entries, ...prev].slice(0, 50));
        }
        break;
      }

      case 'response': {
        setAronStateWithTimeout('SPEAKING', 3000);
        setLastResponseText(response.content);
        setCurrentTask('');

        const msg: ChatMessage = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: response.content,
          timestamp: new Date(),
          actions: response.actions,
          provider: response.provider,
          model: response.model,
        };
        setMessages((prev) => [...prev, msg]);

        if (response.session_id) setSessionId(response.session_id);
        if (response.provider) setLastProvider(response.provider);
        if (response.model) setLastModel(response.model);

        // Build audit entries
        if (response.actions?.length) {
          const entries: AuditEntry[] = response.actions
            .filter((a) => a.status === 'success' || a.status === 'error')
            .map((a, i) => ({
              id: Date.now() + i,
              plugin_name: a.plugin_name ?? 'unknown',
              action_name: a.action_name ?? 'unknown',
              parameters: a.parameters ?? {},
              result: a.result,
              risk_tier: a.risk_tier,
              status: a.status,
              created_at: new Date().toISOString(),
            }));
          setAuditEntries((prev) => [...entries, ...prev].slice(0, 50));
        }
        break;
      }

      case 'tts_audio': {
        if (response.data) {
          playAudioBase64(response.data, response.format || 'mp3');
        }
        break;
      }

      case 'confirm_request': {
        setAronState('IDLE');
        setCurrentTask('Awaiting confirmation...');
        setConfirmRequest({
          session_id: response.session_id ?? '',
          token: response.token ?? '',
          plugin_name: response.plugin_name ?? '',
          action_name: response.action_name ?? '',
          parameters: response.parameters ?? {},
          risk_tier: response.risk_tier ?? 2,
          message: response.content,
          action_description: response.action_description ?? '',
        });
        break;
      }

      case 'status': {
        const content = response.content;
        if (content === 'thinking') {
          setAronState('THINKING');
          setCurrentTask('Processing request...');
        } else if (content === 'executing') {
          setAronState('EXECUTING');
        }
        break;
      }

      case 'error': {
        setAronStateWithTimeout('ERROR', 4000);
        setCurrentTask('');
        const msg: ChatMessage = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: response.content,
          timestamp: new Date(),
        };
        setMessages((prev) => [...prev, msg]);
        setLastResponseText(response.content);
        break;
      }
    }
  }, [wsResponse]);

  /* ── Send message ────────────────────────────────────────────── */
  const handleSend = useCallback(
    (text: string) => {
      const msg: ChatMessage = {
        id: crypto.randomUUID(),
        role: 'user',
        content: text,
        timestamp: new Date(),
      };
      setMessages((prev) => [...prev, msg]);
      setAronState('THINKING');
      setCurrentTask(text);

      sendMessage({
        type: 'message',
        content: text,
        session_id: sessionId,
        preset: activePreset,
      });
    },
    [sendMessage, sessionId, activePreset]
  );

  /* ── Cycle preset helper ─────────────────────────────────────── */
  const handleCyclePreset = useCallback(() => {
    setActivePreset((prev) => {
      const idx = PRESET_LIST.indexOf(prev);
      const next = PRESET_LIST[(idx + 1) % PRESET_LIST.length];
      return next;
    });
  }, []);

  /* ── Confirm / Deny ──────────────────────────────────────────── */
  const handleApprove = useCallback(() => {
    if (!confirmRequest) return;
    sendMessage({
      type: 'confirm',
      session_id: confirmRequest.session_id,
      token: confirmRequest.token,
      approved: true,
    });
    setConfirmRequest(null);
    setAronState('EXECUTING');
    setCurrentTask(`${confirmRequest.plugin_name} → ${confirmRequest.action_name}`);
  }, [confirmRequest, sendMessage]);

  const handleDeny = useCallback(() => {
    if (!confirmRequest) return;
    sendMessage({
      type: 'confirm',
      session_id: confirmRequest.session_id,
      token: confirmRequest.token,
      approved: false,
    });
    setConfirmRequest(null);
    setCurrentTask('');
  }, [confirmRequest, sendMessage]);

  /* ── Kill switch ──────────────────────────────────────────────── */
  const handleStop = useCallback(() => {
    sendMessage({ type: 'stop', session_id: sessionId });
    setConfirmRequest(null);
    setAronState('IDLE');
    setCurrentTask('');
  }, [sendMessage, sessionId]);

  /* ── Save settings ───────────────────────────────────────────── */
  const handleSaveSettings = useCallback((newSettings: AppSettings) => {
    setSettings(newSettings);
    localStorage.setItem('aron_settings', JSON.stringify(newSettings));
  }, []);

  /* ── Mic toggle — triggers voice pipeline ─────────────────── */
  const handleToggleMic = useCallback(() => {
    setIsListening((prev) => {
      const next = !prev;
      if (next) {
        setAronState('LISTENING');
        startVoice();
      } else {
        stopVoice();
      }
      return next;
    });
  }, [startVoice, stopVoice]);

  /* ── Handle voice WebSocket events ──────────────────────────── */
  useEffect(() => {
    if (!lastVoiceEvent) return;
    const ev = lastVoiceEvent as WsResponse;

    if (ev.type === 'state_changed' && ev.state) {
      setAronState(ev.state);
      if (ev.state === 'IDLE' || ev.state === 'ERROR') {
        setIsListening(false);
      }
    }

    if (ev.type === 'transcription') {
      const text = ev.content || '';
      if (text) {
        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: 'user',
            content: text,
            timestamp: new Date(),
          },
        ]);
        setCurrentTask(text);
      }
    }

    if (ev.type === 'response') {
      setLastResponseText(ev.content);
      setCurrentTask('');
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: ev.content,
          timestamp: new Date(),
          actions: ev.actions,
          provider: ev.provider,
          model: ev.model,
        },
      ]);
      if (ev.session_id) setSessionId(ev.session_id);
      if (ev.provider) setLastProvider(ev.provider);
      if (ev.model) setLastModel(ev.model);
    }

    if (ev.type === 'error') {
      setLastResponseText(ev.content);
      setIsListening(false);
    }
  }, [lastVoiceEvent]);

  /* ── Escape key — emergency stop ─────────────────────────────── */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsListening(false);
        setAronState('IDLE');
        setCurrentTask('');
        cancelVoice();
        stopAudio();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [cancelVoice]);

  /* ── Onboarding ──────────────────────────────────────────────── */
  if (showOnboarding) {
    return <OnboardingFlow onComplete={() => setShowOnboarding(false)} />;
  }

  /* ── Derive waveform state ───────────────────────────────────── */
  const waveState: 'idle' | 'listening' | 'speaking' =
    aronState === 'LISTENING'
      ? 'listening'
      : aronState === 'SPEAKING'
      ? 'speaking'
      : 'idle';

  return (
    <>
      {/* ── Background layer ─────────────────────────────────── */}
      <div className="hud-bg" aria-hidden="true" />

      {/* ── Main HUD Grid ────────────────────────────────────── */}
      <div className="hud-root">
        {/* Header */}
        <HUDHeader
          state={aronState}
          connectionStatus={status}
          activePreset={activePreset}
          onOpenIntelligence={() => setShowIntelligence(true)}
          onCyclePreset={handleCyclePreset}
          onSettings={() => setShowSettings(true)}
          onStop={handleStop}
        />

        {/* Left — System */}
        <SystemPanel
          connectionStatus={status}
          provider={lastProvider}
          model={lastModel}
          activePreset={activePreset}
        />

        {/* Center — AI Core */}
        <main className="hud-center">
          <AICore state={aronState} onClick={handleToggleMic} />

          {/* Current task hint */}
          <div className="current-task">{currentTask}</div>

          {/* Waveform */}
          <VoiceWaveform state={waveState} />

          {/* Transcript & Conversation Container */}
          <div className="hud-interaction">
            <Transcript messages={messages} />

            <CommandInput
              onSend={handleSend}
              isListening={isListening}
              onToggleMic={handleToggleMic}
              disabled={aronState === 'OFFLINE'}
            />
          </div>
        </main>

        {/* Right — Activity */}
        <ActivityPanel entries={auditEntries} />

        {/* Footer */}
        <footer className="hud-footer">
          <div className="footer-left">
            <div className="footer-item">
              <span className={`dot ${status === 'connected' ? '' : 'inactive'}`} />
              BACKEND {status.toUpperCase()}
            </div>
            <div className="footer-item">
              <span className={`dot ${isListening ? '' : 'inactive'}`} />
              MIC {isListening ? 'ACTIVE' : 'OFF'}
            </div>
          </div>
          <div className="footer-right">
            <div className="footer-security">● SECURITY ACTIVE</div>
            <div className="footer-item" style={{ color: 'var(--text-muted)' }}>
              ARON OS v2.0 (JARVIS) &nbsp;·&nbsp; ESC to stop
            </div>
          </div>
        </footer>
      </div>

      {/* ── Overlays ─────────────────────────────────────────── */}
      {confirmRequest && (
        <ConfirmationModal
          request={confirmRequest}
          onApprove={handleApprove}
          onDeny={handleDeny}
        />
      )}

      <IntelligenceDashboard
        isOpen={showIntelligence}
        onClose={() => setShowIntelligence(false)}
        activePreset={activePreset}
        onSelectPreset={(p) => setActivePreset(p)}
      />

      <SettingsPanel
        isOpen={showSettings}
        onClose={() => setShowSettings(false)}
        onSave={handleSaveSettings}
        currentSettings={settings}
      />
    </>
  );
}

export default App;
