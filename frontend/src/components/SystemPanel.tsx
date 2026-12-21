import { useEffect, useState } from 'react';
import type { SystemMetrics, HardwareProfile } from '../lib/types';

interface Props {
  connectionStatus: 'connecting' | 'connected' | 'disconnected' | 'error';
  provider: string;
  model: string;
  activePreset: string;
}

function useSystemMetrics(): SystemMetrics {
  const [metrics, setMetrics] = useState<SystemMetrics>({ cpu: 0, memory: 0, disk: 0, network: false });

  useEffect(() => {
    const fetchMetrics = async () => {
      try {
        const res = await fetch('http://127.0.0.1:8420/api/system');
        if (res.ok) {
          const data = await res.json();
          setMetrics({
            cpu: data.cpu ?? 0,
            memory: data.memory ?? 0,
            disk: data.disk ?? 0,
            network: data.network ?? false,
          });
        }
      } catch {
        // Backend not available — keep last known values
      }
    };
    fetchMetrics();
    const interval = setInterval(fetchMetrics, 3000);
    return () => clearInterval(interval);
  }, []);

  return metrics;
}

function MetricBar({ value }: { value: number }) {
  return (
    <div className="sys-bar">
      <div className="sys-bar-fill" style={{ width: `${Math.min(value, 100)}%` }} />
    </div>
  );
}

export function SystemPanel({ connectionStatus, provider, model, activePreset }: Props) {
  const metrics = useSystemMetrics();
  const [hw, setHw] = useState<HardwareProfile | null>(null);

  useEffect(() => {
    fetch('http://127.0.0.1:8420/api/hardware')
      .then((r) => r.json())
      .then((d) => setHw(d.hardware))
      .catch(() => {});
  }, []);

  const connColor: Record<string, string> = {
    connected: 'var(--success)',
    connecting: 'var(--warning)',
    disconnected: 'var(--text-dim)',
    error: 'var(--error)',
  };

  return (
    <div className="hud-left hud-panel">
      <div className="hud-panel-title">SYSTEM SPECS</div>

      {/* CPU */}
      <div className="sys-metric">
        <span className="sys-metric-label">CPU ({hw?.cpu_cores ?? 8}C)</span>
        <span className="sys-metric-value">{metrics.cpu.toFixed(0)}%</span>
      </div>
      <MetricBar value={metrics.cpu} />

      {/* RAM */}
      <div className="sys-metric">
        <span className="sys-metric-label">MEMORY ({hw?.ram_gb ?? 8}GB)</span>
        <span className="sys-metric-value">{metrics.memory.toFixed(0)}%</span>
      </div>
      <MetricBar value={metrics.memory} />

      {/* DISK */}
      <div className="sys-metric">
        <span className="sys-metric-label">DISK</span>
        <span className="sys-metric-value">{(metrics.disk ?? 0).toFixed(0)}%</span>
      </div>
      <MetricBar value={metrics.disk ?? 0} />

      {/* Hardware Accel */}
      <div className="sys-metric">
        <span className="sys-metric-label">ACCEL</span>
        <span
          className="sys-metric-value"
          style={{ color: hw?.gpu_available ? 'var(--success)' : 'var(--warning)', fontSize: '9px' }}
        >
          {hw?.gpu_available ? 'GPU ACCEL' : 'CPU INTEL'}
        </span>
      </div>

      {/* AI Status block */}
      <div className="ai-status-block">
        <div className="ai-status-row">
          <span className="ai-status-key">API</span>
          <span className="ai-status-val" style={{ color: connColor[connectionStatus] }}>
            {connectionStatus.toUpperCase()}
          </span>
        </div>
        <div className="ai-status-row">
          <span className="ai-status-key">PRESET</span>
          <span className="ai-status-val" style={{ color: 'var(--cyan)' }}>
            {activePreset.toUpperCase().replace('-', ' ')}
          </span>
        </div>
        {provider && (
          <div className="ai-status-row">
            <span className="ai-status-key">PROVIDER</span>
            <span className="ai-status-val">{provider.toUpperCase()}</span>
          </div>
        )}
        {model && (
          <div className="ai-status-row">
            <span className="ai-status-key">MODEL</span>
            <span
              className="ai-status-val"
              style={{ fontSize: '8px', maxWidth: '100px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >
              {model}
            </span>
          </div>
        )}
        <div className="ai-status-row">
          <span className="ai-status-key">SECURITY</span>
          <span className="ai-status-val">4-TIER ACTIVE</span>
        </div>
      </div>
    </div>
  );
}
