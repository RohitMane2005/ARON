import { useEffect, useState } from 'react';
import type { AronState } from '../lib/types';

interface Props {
  state: AronState;
  connectionStatus: 'connecting' | 'connected' | 'disconnected' | 'error';
  activePreset: string;
  onOpenIntelligence: () => void;
  onCyclePreset: () => void;
  onSettings: () => void;
  onStop: () => void;
}

const STATE_STATUS: Record<AronState, { text: string; color: string }> = {
  IDLE: { text: 'SYSTEM ONLINE', color: 'var(--success)' },
  LISTENING: { text: 'LISTENING', color: 'var(--cyan-bright)' },
  UNDERSTANDING: { text: 'PROCESSING VOICE', color: 'var(--cyan)' },
  THINKING: { text: 'PROCESSING', color: 'var(--purple)' },
  EXECUTING: { text: 'EXECUTING', color: 'var(--success)' },
  SPEAKING: { text: 'SPEAKING', color: 'var(--cyan-bright)' },
  SUCCESS: { text: 'COMPLETE', color: 'var(--success)' },
  WARNING: { text: 'WARNING', color: 'var(--warning)' },
  ERROR: { text: 'ERROR', color: 'var(--error)' },
  OFFLINE: { text: 'OFFLINE', color: 'var(--text-dim)' },
};

export function HUDHeader({
  state,
  connectionStatus,
  activePreset,
  onOpenIntelligence,
  onCyclePreset,
  onSettings,
  onStop,
}: Props) {
  const [time, setTime] = useState('');
  const [date, setDate] = useState('');

  useEffect(() => {
    const update = () => {
      const now = new Date();
      setTime(now.toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }));
      setDate(now.toLocaleDateString('en-US', { weekday: 'short', day: '2-digit', month: 'short' }).toUpperCase());
    };
    update();
    const interval = setInterval(update, 1000);
    return () => clearInterval(interval);
  }, []);

  const status = STATE_STATUS[state];
  const isConnected = connectionStatus === 'connected';

  return (
    <header className="hud-header">
      {/* Left — Logo */}
      <div className="hud-logo">
        <div>
          <div className="hud-logo-text">ARON</div>
          <div className="hud-logo-sub">PERSONAL AI SYSTEM</div>
        </div>
      </div>

      {/* Center — Status & Preset Pill */}
      <div className="hud-header-center" style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
        <div
          className={`hud-status-dot ${!isConnected ? 'offline' : ''} ${state === 'ERROR' ? 'error' : ''}`}
          style={{ color: status.color }}
        >
          <span className="dot" style={{ background: status.color, boxShadow: `0 0 6px ${status.color}` }} />
          {status.text}
        </div>

        {/* Preset Switcher Pill */}
        <button
          className="hud-btn"
          onClick={onCyclePreset}
          title="Click to switch Agent Archetype"
          style={{
            fontSize: '10px',
            padding: '2px 8px',
            borderColor: 'var(--border-bright)',
            color: 'var(--cyan)',
            background: 'rgba(0, 217, 255, 0.06)',
            borderRadius: '12px',
          }}
        >
          MODE: {activePreset.toUpperCase().replace('-', ' ')}
        </button>
      </div>

      {/* Right — Time + Controls */}
      <div className="hud-header-right">
        <div className="hud-time">
          <div style={{ fontSize: '12px' }}>{time}</div>
          <div style={{ fontSize: '9px', color: 'var(--text-muted)', textAlign: 'right' }}>{date}</div>
        </div>

        <button
          className="hud-btn"
          onClick={onOpenIntelligence}
          title="Open Jarvis Intelligence Dashboard"
          style={{ borderColor: 'var(--cyan)', color: 'var(--cyan-bright)' }}
        >
          ⚡ INTEL
        </button>

        <button
          className="hud-btn"
          onClick={onStop}
          id="hud-stop-btn"
          title="Cancel any pending confirmation and reset to idle"
          style={{ borderColor: 'var(--error)', color: 'var(--error)' }}
        >
          ■ STOP
        </button>

        <button className="hud-btn" onClick={onSettings} id="hud-settings-btn" title="Open Settings">
          SETTINGS
        </button>
      </div>
    </header>
  );
}
