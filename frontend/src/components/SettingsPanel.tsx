import { useState } from 'react';
import type { AppSettings, ProviderType } from '../lib/types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  onSave: (settings: AppSettings) => void;
  currentSettings: AppSettings;
}

export function SettingsPanel({ isOpen, onClose, onSave, currentSettings }: Props) {
  const [form, setForm] = useState<AppSettings>(currentSettings);

  if (!isOpen) return null;

  const handleSave = () => {
    onSave(form);
    onClose();
  };

  return (
    <div className="settings-overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="settings-panel" role="dialog" aria-modal="true" aria-label="Aron Settings">
        <div className="settings-title">ARON CONFIGURATION</div>

        <div style={{ maxHeight: '65vh', overflowY: 'auto', paddingRight: '6px' }}>
          {/* AI Providers Section */}
          <div className="settings-section">
            <div className="settings-section-title">AI ENGINE PROVIDERS (MULTI-PROVIDER)</div>

            <div className="settings-field">
              <label className="settings-label" htmlFor="primary-provider">Primary Intelligence Provider</label>
              <select
                id="primary-provider"
                className="settings-select"
                value={form.primaryProvider}
                onChange={(e) => setForm({ ...form, primaryProvider: e.target.value as ProviderType })}
              >
                <option value="groq">Groq (Ultra-Fast Cloud Inference)</option>
                <option value="ollama">Ollama (100% Local / Offline / Zero Cost)</option>
                <option value="openai">OpenAI (GPT-4o / GPT-4o-mini)</option>
                <option value="anthropic">Anthropic (Claude 3.5 Sonnet / Haiku)</option>
                <option value="gemini">Google Gemini (Gemini 2.0 Flash)</option>
              </select>
            </div>

            <div className="settings-field">
              <label className="settings-label" htmlFor="fallback-provider">Fallback Provider</label>
              <select
                id="fallback-provider"
                className="settings-select"
                value={form.fallbackProvider || 'openai'}
                onChange={(e) => setForm({ ...form, fallbackProvider: e.target.value as ProviderType })}
              >
                <option value="openai">OpenAI</option>
                <option value="groq">Groq</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic</option>
                <option value="ollama">Ollama (Local)</option>
              </select>
            </div>

            {/* Prefer Local Toggle */}
            <div className="settings-field" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: '6px' }}>
              <label className="settings-label" htmlFor="prefer-local" style={{ margin: 0 }}>
                Prefer Local Inference When Available
              </label>
              <input
                id="prefer-local"
                type="checkbox"
                checked={form.preferLocal || false}
                onChange={(e) => setForm({ ...form, preferLocal: e.target.checked })}
                style={{ accentColor: 'var(--cyan)', transform: 'scale(1.2)' }}
              />
            </div>
          </div>

          {/* Provider Credentials */}
          <div className="settings-section">
            <div className="settings-section-title">CREDENTIALS & ENDPOINTS</div>

            {/* Ollama Local */}
            <div className="settings-field">
              <label className="settings-label" htmlFor="ollama-url">Ollama Base URL (Local)</label>
              <input
                id="ollama-url"
                type="text"
                className="settings-input"
                placeholder="http://localhost:11434"
                value={form.ollamaBaseUrl || 'http://localhost:11434'}
                onChange={(e) => setForm({ ...form, ollamaBaseUrl: e.target.value })}
              />
            </div>

            <div className="settings-field">
              <label className="settings-label" htmlFor="ollama-model">Ollama Default Model</label>
              <input
                id="ollama-model"
                type="text"
                className="settings-input"
                placeholder="llama3.1:8b"
                value={form.ollamaModel || 'llama3.1:8b'}
                onChange={(e) => setForm({ ...form, ollamaModel: e.target.value })}
              />
            </div>

            {/* Groq Key */}
            <div className="settings-field">
              <label className="settings-label" htmlFor="groq-key">Groq API Key</label>
              <input
                id="groq-key"
                type="password"
                className="settings-input"
                placeholder="gsk_..."
                value={form.groqApiKey || ''}
                onChange={(e) => setForm({ ...form, groqApiKey: e.target.value })}
              />
            </div>

            {/* Anthropic Key */}
            <div className="settings-field">
              <label className="settings-label" htmlFor="anthropic-key">Anthropic API Key</label>
              <input
                id="anthropic-key"
                type="password"
                className="settings-input"
                placeholder="sk-ant-..."
                value={form.anthropicApiKey || ''}
                onChange={(e) => setForm({ ...form, anthropicApiKey: e.target.value })}
              />
            </div>

            {/* Gemini Key */}
            <div className="settings-field">
              <label className="settings-label" htmlFor="gemini-key">Google Gemini API Key</label>
              <input
                id="gemini-key"
                type="password"
                className="settings-input"
                placeholder="AIzaSy..."
                value={form.geminiApiKey || ''}
                onChange={(e) => setForm({ ...form, geminiApiKey: e.target.value })}
              />
            </div>

            {/* OpenAI Key */}
            <div className="settings-field">
              <label className="settings-label" htmlFor="openai-key">OpenAI API Key</label>
              <input
                id="openai-key"
                type="password"
                className="settings-input"
                placeholder="sk-..."
                value={form.openaiApiKey || ''}
                onChange={(e) => setForm({ ...form, openaiApiKey: e.target.value })}
              />
            </div>
          </div>

          {/* Connection */}
          <div className="settings-section">
            <div className="settings-section-title">CONNECTION</div>
            <div className="settings-field">
              <label className="settings-label" htmlFor="backend-url">Backend WebSocket URL</label>
              <input
                id="backend-url"
                className="settings-input"
                value={form.backendUrl}
                onChange={(e) => setForm({ ...form, backendUrl: e.target.value })}
              />
            </div>
          </div>
        </div>

        <div className="settings-footer">
          <button className="btn-ghost" onClick={onClose} id="settings-cancel">CANCEL</button>
          <button className="btn-primary" onClick={handleSave} id="settings-save">SAVE</button>
        </div>
      </div>
    </div>
  );
}
