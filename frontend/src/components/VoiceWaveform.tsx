import { useEffect, useState } from 'react';

interface Props {
  state: 'idle' | 'listening' | 'speaking';
}

const BAR_COUNT = 12;

export function VoiceWaveform({ state }: Props) {
  const [heights, setHeights] = useState<number[]>(Array(BAR_COUNT).fill(2));

  useEffect(() => {
    if (state === 'idle') {
      setHeights(Array(BAR_COUNT).fill(2));
      return;
    }

    const interval = setInterval(() => {
      setHeights(
        Array.from({ length: BAR_COUNT }, () =>
          state === 'speaking'
            ? 4 + Math.random() * 22
            : 4 + Math.random() * 16
        )
      );
    }, state === 'speaking' ? 80 : 150);

    return () => clearInterval(interval);
  }, [state]);

  return (
    <div className={`waveform ${state}`} aria-hidden="true">
      {heights.map((h, i) => (
        <div
          key={i}
          className="waveform-bar"
          style={{ height: `${h}px` }}
        />
      ))}
    </div>
  );
}
