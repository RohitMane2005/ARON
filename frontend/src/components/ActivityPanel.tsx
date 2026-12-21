import type { AuditEntry } from '../lib/types';

interface Props {
  entries: AuditEntry[];
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit' });
  } catch {
    return '--:--';
  }
}

function statusIcon(status: string): string {
  if (status === 'success') return '✓';
  if (status === 'error') return '✗';
  if (status === 'blocked') return '⊘';
  if (status === 'cancelled') return '○';
  return '●';
}

export function ActivityPanel({ entries }: Props) {
  return (
    <div className="hud-right hud-panel">
      <div className="hud-panel-title">ACTIVITY</div>
      <div className="activity-list">
        {entries.length === 0 && (
          <div style={{ fontSize: '10px', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', marginTop: '8px' }}>
            No actions yet.
          </div>
        )}
        {entries.map((entry) => (
          <div key={entry.id} className="activity-item">
            <div className={`activity-status ${entry.status}`}>
              {statusIcon(entry.status)} {entry.status.toUpperCase()}
            </div>
            <div className="activity-name">
              {entry.plugin_name}.{entry.action_name}
            </div>
            <div className="activity-time">{formatTime(entry.created_at)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
