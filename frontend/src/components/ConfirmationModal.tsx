import type { ConfirmRequest } from '../lib/types';

interface Props {
  request: ConfirmRequest;
  onApprove: () => void;
  onDeny: () => void;
}

const RISK_LABELS: Record<number, string> = {
  0: 'PASSIVE',
  1: 'LOW RISK',
  2: 'MEDIUM RISK',
  3: 'HIGH RISK',
  4: 'CRITICAL',
};

export function ConfirmationModal({ request, onApprove, onDeny }: Props) {
  const isDangerous = request.risk_tier >= 3;

  return (
    <div className="confirm-overlay" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="confirm-dialog">
        <div className="confirm-title" id="confirm-title">
          ⚠ CONFIRMATION REQUIRED
        </div>

        <div className="confirm-action">
          {request.action_description || `${request.plugin_name} → ${request.action_name}`}
        </div>

        <div className="confirm-description">
          {request.message}
        </div>

        {Object.keys(request.parameters).length > 0 && (
          <div
            style={{
              fontFamily: 'var(--font-mono)',
              fontSize: '10px',
              background: 'var(--bg-surface)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--r-sm)',
              padding: 'var(--sp-3)',
              marginBottom: 'var(--sp-4)',
              color: 'var(--text-dim)',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-all',
            }}
          >
            {JSON.stringify(request.parameters, null, 2)}
          </div>
        )}

        <div className="confirm-risk">
          RISK LEVEL: {RISK_LABELS[request.risk_tier] ?? `TIER ${request.risk_tier}`}
          {isDangerous && ' — This action may not be reversible.'}
        </div>

        <div className="confirm-buttons">
          <button className="btn-cancel" onClick={onDeny} id="confirm-cancel">
            CANCEL
          </button>
          <button
            className={`btn-confirm ${isDangerous ? 'danger' : ''}`}
            onClick={onApprove}
            id="confirm-approve"
          >
            CONFIRM
          </button>
        </div>
      </div>
    </div>
  );
}
