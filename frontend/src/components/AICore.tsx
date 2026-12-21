import { useEffect, useRef } from 'react';
import type { AronState } from '../lib/types';

interface Props {
  state: AronState;
  onClick?: () => void;
}

const STATE_LABELS: Record<AronState, string> = {
  IDLE: 'STANDBY',
  LISTENING: 'LISTENING',
  UNDERSTANDING: 'UNDERSTANDING',
  THINKING: 'THINKING',
  EXECUTING: 'EXECUTING',
  SPEAKING: 'SPEAKING',
  SUCCESS: 'COMPLETE',
  WARNING: 'WARNING',
  ERROR: 'ERROR',
  OFFLINE: 'OFFLINE',
};

export function AICore({ state, onClick }: Props) {
  const particleRef = useRef<HTMLDivElement>(null);

  // Animate particles based on state
  useEffect(() => {
    const container = particleRef.current;
    if (!container) return;

    container.innerHTML = '';
    if (state === 'IDLE' || state === 'OFFLINE') return;

    const count = state === 'THINKING' || state === 'EXECUTING' ? 12 : 6;
    const particles: HTMLElement[] = [];

    for (let i = 0; i < count; i++) {
      const p = document.createElement('div');
      p.className = 'particle';
      const angle = (i / count) * 360;
      const radius = 40 + Math.random() * 40;
      const x = 90 + Math.cos((angle * Math.PI) / 180) * radius;
      const y = 90 + Math.sin((angle * Math.PI) / 180) * radius;
      p.style.left = `${x}px`;
      p.style.top = `${y}px`;
      p.style.animationDelay = `${Math.random() * 2}s`;
      p.style.animation = `particleFade ${1 + Math.random()}s ease-in-out infinite`;
      particles.push(p);
      container.appendChild(p);
    }

    return () => {
      container.innerHTML = '';
    };
  }, [state]);

  return (
    <div className="ai-core-wrapper">
      <div
        className={`ai-core state-${state}`}
        onClick={onClick}
        role="button"
        aria-label={`Aron AI Core — ${STATE_LABELS[state]}`}
        title="Click to activate voice input"
      >
        {/* Orbital rings */}
        <div className="ai-core-ring ai-core-ring-1" />
        <div className="ai-core-ring ai-core-ring-2" />
        <div className="ai-core-ring ai-core-ring-3" />

        {/* Particle field */}
        <div className="ai-core-particles" ref={particleRef} />

        {/* Center orb */}
        <div className="ai-core-orb" />
      </div>

      {/* State label */}
      <div className={`state-label ${state}`}>
        {STATE_LABELS[state]}
      </div>
    </div>
  );
}
