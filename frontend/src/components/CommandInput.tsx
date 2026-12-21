import { useState, useRef, useEffect } from 'react';

interface Props {
  onSend: (text: string) => void;
  isListening: boolean;
  onToggleMic: () => void;
  disabled?: boolean;
}

export function CommandInput({ onSend, isListening, onToggleMic, disabled }: Props) {
  const [value, setValue] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // Focus on mount
    inputRef.current?.focus();
  }, []);

  const handleSubmit = () => {
    const text = value.trim();
    if (!text || disabled) return;
    setValue('');
    onSend(text);
  };

  return (
    <div className="hud-input-row">
      <input
        ref={inputRef}
        className="hud-input"
        placeholder="Ask Aron anything..."
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSubmit();
          }
        }}
        disabled={disabled}
        aria-label="Command input"
        id="aron-command-input"
      />
      <button
        className={`hud-mic-btn ${isListening ? 'active' : ''}`}
        onClick={onToggleMic}
        title={isListening ? 'Stop listening' : 'Start voice input'}
        aria-label={isListening ? 'Stop voice input' : 'Start voice input'}
      >
        🎤
      </button>
      <button
        className="hud-send-btn"
        onClick={handleSubmit}
        disabled={!value.trim() || disabled}
        title="Send message"
        aria-label="Send message"
      >
        ↑
      </button>
    </div>
  );
}
