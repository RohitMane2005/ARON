import { useState } from 'react';
import type { AppSettings } from '../lib/types';
import { DEFAULT_SETTINGS } from '../lib/types';

interface Props {
  onComplete: () => void;
}

const STEPS = [
  {
    title: 'Welcome to Aron',
    desc: 'Your personal AI computer interface. Aron understands natural language, executes tools, and controls your PC safely.',
  },
  {
    title: 'Choose AI Provider',
    desc: 'Aron uses cloud AI to understand your requests. Start with Groq for the fastest responses.',
  },
  {
    title: 'Add API Key',
    desc: 'Your API key is stored locally on your machine and never sent anywhere except the AI provider.',
  },
  {
    title: 'Ready',
    desc: 'Aron is configured. You can now speak or type to interact. Say "Open Chrome" or ask anything.',
  },
];

export function OnboardingFlow({ onComplete }: Props) {
  const [step, setStep] = useState(0);
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);

  const handleComplete = () => {
    localStorage.setItem('aron_settings', JSON.stringify(settings));
    localStorage.setItem('aron_onboarded', '1');
    onComplete();
  };

  const isLast = step === STEPS.length - 1;

  return (
    <div className="onboarding-root">
      {/* BG */}
      <div className="hud-bg" />

      <div className="onboarding-card">
        {/* Logo */}
        <div className="onboarding-logo">ARON</div>
        <div className="onboarding-sub">PERSONAL AI SYSTEM v1.0</div>

        {/* Progress */}
        <div className="onboarding-progress">
          {STEPS.map((_, i) => (
            <div key={i} className={`onboarding-dot ${i === step ? 'active' : ''}`} />
          ))}
        </div>

        {/* Step content */}
        <div className="onboarding-step-title">{STEPS[step].title}</div>
        <div className="onboarding-step-desc">{STEPS[step].desc}</div>

        {/* Step-specific fields */}
        {step === 1 && (
          <div style={{ marginBottom: 'var(--sp-6)', textAlign: 'left' }}>
            <label className="settings-label">Primary Provider</label>
            <select
              className="settings-select"
              value={settings.primaryProvider}
              onChange={(e) => setSettings({ ...settings, primaryProvider: e.target.value as 'groq' | 'openai' })}
            >
              <option value="groq">Groq (Recommended)</option>
              <option value="openai">OpenAI</option>
            </select>
          </div>
        )}

        {step === 2 && (
          <div style={{ marginBottom: 'var(--sp-6)', textAlign: 'left' }}>
            {settings.primaryProvider === 'groq' ? (
              <div className="settings-field">
                <label className="settings-label">Groq API Key</label>
                <input
                  type="password"
                  className="settings-input"
                  placeholder="gsk_..."
                  value={settings.groqApiKey}
                  onChange={(e) => setSettings({ ...settings, groqApiKey: e.target.value })}
                />
                <div style={{ fontSize: '10px', color: 'var(--text-dim)', marginTop: '6px', fontFamily: 'var(--font-mono)' }}>
                  Get your free key at console.groq.com
                </div>
              </div>
            ) : (
              <div className="settings-field">
                <label className="settings-label">OpenAI API Key</label>
                <input
                  type="password"
                  className="settings-input"
                  placeholder="sk-..."
                  value={settings.openaiApiKey}
                  onChange={(e) => setSettings({ ...settings, openaiApiKey: e.target.value })}
                />
              </div>
            )}
          </div>
        )}

        {/* Navigation */}
        <div style={{ display: 'flex', gap: '12px', justifyContent: 'center' }}>
          {step > 0 && (
            <button className="btn-ghost" onClick={() => setStep(step - 1)}>BACK</button>
          )}
          {isLast ? (
            <button className="btn-primary" onClick={handleComplete} id="onboarding-start">
              LAUNCH ARON
            </button>
          ) : (
            <button className="btn-primary" onClick={() => setStep(step + 1)} id="onboarding-next">
              {step === 0 ? 'GET STARTED' : 'NEXT'}
            </button>
          )}
        </div>

        {step > 0 && (
          <button
            style={{ marginTop: '16px', background: 'none', border: 'none', color: 'var(--text-muted)', fontSize: '10px', cursor: 'pointer', fontFamily: 'var(--font-mono)', letterSpacing: '1px' }}
            onClick={handleComplete}
          >
            SKIP SETUP
          </button>
        )}
      </div>
    </div>
  );
}
