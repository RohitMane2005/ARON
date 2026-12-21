import { useState, useEffect } from 'react';
import type {
  HardwareProfile,
  ModelCatalogItem,
  AgentPresetItem,
  MCPServerInfo,
  TraceStats,
  TraceItem,
  VectorStats,
  PluginInfo,
} from '../lib/types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  activePreset: string;
  onSelectPreset: (presetName: string) => void;
}

export function IntelligenceDashboard({
  isOpen,
  onClose,
  activePreset,
  onSelectPreset,
}: Props) {
  const [tab, setTab] = useState<'hardware' | 'presets' | 'tools' | 'memory'>('hardware');
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [models, setModels] = useState<ModelCatalogItem[]>([]);
  const [presets, setPresets] = useState<AgentPresetItem[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [mcpServers, setMcpServers] = useState<MCPServerInfo[]>([]);
  const [traceStats, setTraceStats] = useState<TraceStats | null>(null);
  const [traces, setTraces] = useState<TraceItem[]>([]);
  const [vectorStats, setVectorStats] = useState<VectorStats | null>(null);
  const [indexDir, setIndexDir] = useState('c:\\Users\\hp\\Desktop\\ARON');
  const [indexStatus, setIndexStatus] = useState('');
  const [providerFilter, setProviderFilter] = useState('all');

  useEffect(() => {
    if (!isOpen) return;

    // Fetch hardware & recommendations
    fetch('http://127.0.0.1:8420/api/hardware')
      .then((r) => r.json())
      .then((data) => setHardware(data.hardware || null))
      .catch(() => {});

    // Fetch models
    fetch('http://127.0.0.1:8420/api/models')
      .then((r) => r.json())
      .then((data) => setModels(data.models || []))
      .catch(() => {});

    // Fetch presets
    fetch('http://127.0.0.1:8420/api/presets')
      .then((r) => r.json())
      .then((data) => setPresets(data.presets || []))
      .catch(() => {});

    // Fetch plugins
    fetch('http://127.0.0.1:8420/api/plugins')
      .then((r) => r.json())
      .then((data) => setPlugins(data.plugins || []))
      .catch(() => {});

    // Fetch MCP servers
    fetch('http://127.0.0.1:8420/api/mcp/servers')
      .then((r) => r.json())
      .then((data) => setMcpServers(data.servers || []))
      .catch(() => {});

    // Fetch traces & stats
    fetch('http://127.0.0.1:8420/api/traces/stats')
      .then((r) => r.json())
      .then((data) => setTraceStats(data))
      .catch(() => {});

    fetch('http://127.0.0.1:8420/api/traces?limit=15')
      .then((r) => r.json())
      .then((data) => setTraces(data.traces || []))
      .catch(() => {});

    // Fetch vector stats
    fetch('http://127.0.0.1:8420/api/vector/stats')
      .then((r) => r.json())
      .then((data) => setVectorStats(data))
      .catch(() => {});
  }, [isOpen]);

  const handleIndexDirectory = async () => {
    if (!indexDir.trim()) return;
    setIndexStatus('Indexing workspace...');
    try {
      const res = await fetch('http://127.0.0.1:8420/api/vector/index', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ directory: indexDir }),
      });
      const data = await res.json();
      if (res.ok) {
        setIndexStatus(`✓ Indexed ${data.files_indexed} files (${data.chunks_created} chunks)`);
        // Refresh stats
        const vsRes = await fetch('http://127.0.0.1:8420/api/vector/stats');
        setVectorStats(await vsRes.json());
      } else {
        setIndexStatus(`Error: ${data.detail || 'Indexing failed'}`);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setIndexStatus(`Failed: ${msg}`);
    }
  };

  if (!isOpen) return null;

  const filteredModels =
    providerFilter === 'all'
      ? models
      : models.filter((m) => m.provider.toLowerCase() === providerFilter.toLowerCase());

  return (
    <div className="settings-overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className="settings-panel"
        style={{ width: '840px', maxWidth: '95vw', maxHeight: '88vh' }}
        role="dialog"
        aria-modal="true"
        aria-label="Intelligence Dashboard"
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div className="settings-title">⚡ JARVIS INTELLIGENCE ENGINE</div>
          <span style={{ fontSize: '10px', color: 'var(--cyan)', letterSpacing: '1px' }}>
            5 CORE PRIMITIVES
          </span>
        </div>

        {/* Tabs */}
        <div style={{ display: 'flex', gap: '8px', borderBottom: '1px solid var(--border)', paddingBottom: '10px', marginTop: '12px' }}>
          <button
            className={`btn-ghost ${tab === 'hardware' ? 'active' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: '11px',
              borderColor: tab === 'hardware' ? 'var(--cyan)' : 'transparent',
              color: tab === 'hardware' ? 'var(--cyan-bright)' : 'var(--text-dim)',
            }}
            onClick={() => setTab('hardware')}
          >
            MODELS & HARDWARE
          </button>
          <button
            className={`btn-ghost ${tab === 'presets' ? 'active' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: '11px',
              borderColor: tab === 'presets' ? 'var(--cyan)' : 'transparent',
              color: tab === 'presets' ? 'var(--cyan-bright)' : 'var(--text-dim)',
            }}
            onClick={() => setTab('presets')}
          >
            AGENT ARCHETYPES
          </button>
          <button
            className={`btn-ghost ${tab === 'tools' ? 'active' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: '11px',
              borderColor: tab === 'tools' ? 'var(--cyan)' : 'transparent',
              color: tab === 'tools' ? 'var(--cyan-bright)' : 'var(--text-dim)',
            }}
            onClick={() => setTab('tools')}
          >
            TOOLS & MCP
          </button>
          <button
            className={`btn-ghost ${tab === 'memory' ? 'active' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: '11px',
              borderColor: tab === 'memory' ? 'var(--cyan)' : 'transparent',
              color: tab === 'memory' ? 'var(--cyan-bright)' : 'var(--text-dim)',
            }}
            onClick={() => setTab('memory')}
          >
            MEMORY & LEARNING
          </button>
        </div>

        {/* Tab 1: Models & Hardware */}
        {tab === 'hardware' && (
          <div style={{ overflowY: 'auto', maxHeight: '55vh', paddingRight: '8px', marginTop: '16px' }}>
            {/* Hardware Card */}
            {hardware && (
              <div
                style={{
                  background: 'rgba(0, 217, 255, 0.04)',
                  border: '1px solid var(--border-bright)',
                  borderRadius: '6px',
                  padding: '12px 16px',
                  marginBottom: '16px',
                }}
              >
                <div style={{ fontSize: '11px', color: 'var(--cyan)', fontWeight: 600, letterSpacing: '1px', marginBottom: '8px' }}>
                  DETECTED HARDWARE SPECS
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px', fontSize: '11px' }}>
                  <div>
                    <span style={{ color: 'var(--text-dim)', display: 'block', fontSize: '10px' }}>CPU CORES</span>
                    <span style={{ color: 'var(--text)', fontWeight: 600 }}>{hardware.cpu_cores} Cores</span>
                  </div>
                  <div>
                    <span style={{ color: 'var(--text-dim)', display: 'block', fontSize: '10px' }}>SYSTEM RAM</span>
                    <span style={{ color: 'var(--text)', fontWeight: 600 }}>{hardware.ram_gb} GB</span>
                  </div>
                  <div>
                    <span style={{ color: 'var(--text-dim)', display: 'block', fontSize: '10px' }}>GPU ACCELERATOR</span>
                    <span style={{ color: hardware.gpu_available ? 'var(--success)' : 'var(--warning)', fontWeight: 600 }}>
                      {hardware.gpu_available ? `${hardware.gpu_name} (${hardware.gpu_vram_gb} GB)` : 'CPU Inference'}
                    </span>
                  </div>
                  <div>
                    <span style={{ color: 'var(--text-dim)', display: 'block', fontSize: '10px' }}>RECOMMENDED QUANT</span>
                    <span style={{ color: 'var(--cyan)', fontWeight: 600 }}>
                      {hardware.recommended_quantization} ({hardware.recommended_max_params})
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* Model Catalog Filters */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                CATALOG: {models.length} MODELS ACROSS 5 PROVIDERS
              </div>
              <div style={{ display: 'flex', gap: '6px' }}>
                {['all', 'groq', 'openai', 'ollama', 'anthropic', 'gemini'].map((p) => (
                  <button
                    key={p}
                    onClick={() => setProviderFilter(p)}
                    style={{
                      background: providerFilter === p ? 'var(--cyan-dim)' : 'transparent',
                      border: `1px solid ${providerFilter === p ? 'var(--cyan)' : 'var(--border)'}`,
                      color: providerFilter === p ? 'var(--cyan-bright)' : 'var(--text-dim)',
                      padding: '2px 8px',
                      fontSize: '9px',
                      borderRadius: '3px',
                      cursor: 'pointer',
                      textTransform: 'uppercase',
                    }}
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>

            {/* Model List */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {filteredModels.map((m) => (
                <div
                  key={m.id}
                  style={{
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border)',
                    borderRadius: '4px',
                    padding: '8px 12px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                  }}
                >
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ fontWeight: 600, color: 'var(--text)', fontSize: '12px' }}>{m.name}</span>
                      <span
                        style={{
                          fontSize: '9px',
                          padding: '1px 6px',
                          borderRadius: '2px',
                          background: m.is_local ? 'rgba(0, 255, 179, 0.15)' : 'rgba(108, 99, 255, 0.15)',
                          color: m.is_local ? 'var(--success)' : 'var(--purple)',
                          textTransform: 'uppercase',
                        }}
                      >
                        {m.is_local ? 'Local LLM' : m.provider}
                      </span>
                      <span
                        style={{
                          fontSize: '9px',
                          color: 'var(--text-dim)',
                        }}
                      >
                        {m.parameter_count}
                      </span>
                    </div>
                    <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: '3px' }}>
                      Context: {(m.context_length / 1000).toFixed(0)}k tokens · Tools: {m.supports_tools ? '✓' : '✗'} · Vision: {m.supports_vision ? '✓' : '✗'} · Speed: {m.speed_tier}
                    </div>
                  </div>
                  <div style={{ textAlign: 'right', fontSize: '10px', color: 'var(--text-dim)' }}>
                    <div>{m.is_local ? 'FREE (Offline)' : `$${m.cost_per_1k_input}/1k tok`}</div>
                    <div style={{ fontSize: '9px', color: 'var(--cyan)' }}>
                      {m.capabilities.slice(0, 2).join(' · ')}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Tab 2: Agent Archetypes */}
        {tab === 'presets' && (
          <div style={{ overflowY: 'auto', maxHeight: '55vh', paddingRight: '8px', marginTop: '16px' }}>
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '12px' }}>
              Select an archetype to tune Aron's reasoning strategy, tool permissions, and step limits for your task.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '12px' }}>
              {presets.map((p) => {
                const isSelected = activePreset === p.name;
                return (
                  <div
                    key={p.name}
                    onClick={() => onSelectPreset(p.name)}
                    style={{
                      background: isSelected ? 'rgba(0, 217, 255, 0.08)' : 'var(--bg-surface)',
                      border: `1px solid ${isSelected ? 'var(--cyan)' : 'var(--border)'}`,
                      borderRadius: '6px',
                      padding: '14px',
                      cursor: 'pointer',
                      transition: 'all 0.2s',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontWeight: 600, color: isSelected ? 'var(--cyan-bright)' : 'var(--text)', fontSize: '13px' }}>
                        {p.display_name}
                      </span>
                      {isSelected && (
                        <span style={{ fontSize: '9px', background: 'var(--cyan)', color: '#000', padding: '1px 6px', borderRadius: '2px', fontWeight: 700 }}>
                          ACTIVE
                        </span>
                      )}
                    </div>
                    <p style={{ fontSize: '11px', color: 'var(--text-dim)', margin: '8px 0', minHeight: '32px' }}>
                      {p.description}
                    </p>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '9px', color: 'var(--text-muted)', borderTop: '1px solid var(--border)', paddingTop: '6px' }}>
                      <span>MAX STEPS: {p.max_steps}</span>
                      <span>SPEED: {p.speed_priority.toUpperCase()}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Tab 3: Tools & MCP */}
        {tab === 'tools' && (
          <div style={{ overflowY: 'auto', maxHeight: '55vh', paddingRight: '8px', marginTop: '16px' }}>
            {/* Native Plugins */}
            <div style={{ fontSize: '11px', color: 'var(--cyan)', fontWeight: 600, letterSpacing: '1px', marginBottom: '8px' }}>
              NATIVE CAPABILITIES ({plugins.length} PLUGINS LOADED)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '8px', marginBottom: '20px' }}>
              {plugins.map((pl) => (
                <div
                  key={pl.name}
                  style={{
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border)',
                    borderRadius: '4px',
                    padding: '8px 12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ fontWeight: 600, color: 'var(--text)', fontSize: '11px' }}>{pl.display_name}</span>
                    <span style={{ fontSize: '9px', color: 'var(--cyan)' }}>{pl.actions.length} actions</span>
                  </div>
                  <div style={{ fontSize: '10px', color: 'var(--text-dim)', marginTop: '2px' }}>{pl.description}</div>
                  <div style={{ fontSize: '8px', color: 'var(--text-muted)', marginTop: '4px' }}>
                    Actions: {pl.actions.map((a) => a.name).join(', ')}
                  </div>
                </div>
              ))}
            </div>

            {/* MCP Servers */}
            <div style={{ fontSize: '11px', color: 'var(--purple)', fontWeight: 600, letterSpacing: '1px', marginBottom: '8px' }}>
              MODEL CONTEXT PROTOCOL (MCP) SERVERS ({mcpServers.length} CONNECTED)
            </div>
            {mcpServers.length === 0 ? (
              <div
                style={{
                  background: 'rgba(108, 99, 255, 0.05)',
                  border: '1px dashed var(--purple-dim)',
                  borderRadius: '4px',
                  padding: '16px',
                  textAlign: 'center',
                  fontSize: '11px',
                  color: 'var(--text-dim)',
                }}
              >
                No external MCP servers configured. Add servers to{' '}
                <code style={{ color: 'var(--cyan)' }}>~/.aron/mcp_servers.json</code> to dynamically inject tools like
                GitHub, PostgreSQL, Slack, or Brave Search.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {mcpServers.map((s) => (
                  <div
                    key={s.name}
                    style={{
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border)',
                      borderRadius: '4px',
                      padding: '8px 12px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span style={{ fontWeight: 600, color: 'var(--text)', fontSize: '11px' }}>{s.name}</span>
                      <span style={{ fontSize: '9px', color: 'var(--success)' }}>CONNECTED ({s.tool_count} tools)</span>
                    </div>
                    <div style={{ fontSize: '9px', color: 'var(--text-dim)', marginTop: '4px' }}>
                      Tools: {s.tools.map((t) => t.name).join(', ')}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Tab 4: Memory & Learning */}
        {tab === 'memory' && (
          <div style={{ overflowY: 'auto', maxHeight: '55vh', paddingRight: '8px', marginTop: '16px' }}>
            {/* Learning Metrics */}
            <div style={{ fontSize: '11px', color: 'var(--cyan)', fontWeight: 600, letterSpacing: '1px', marginBottom: '8px' }}>
              LEARNING LOOP & TRACES
            </div>
            {traceStats && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '10px', marginBottom: '16px' }}>
                <div style={{ background: 'var(--bg-surface)', border: '1px solid var(--border)', padding: '10px', borderRadius: '4px' }}>
                  <div style={{ fontSize: '9px', color: 'var(--text-dim)' }}>TOTAL REQUEST TRACES</div>
                  <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--cyan-bright)' }}>{traceStats.total_traces}</div>
                </div>
                <div style={{ background: 'var(--bg-surface)', border: '1px solid var(--border)', padding: '10px', borderRadius: '4px' }}>
                  <div style={{ fontSize: '9px', color: 'var(--text-dim)' }}>AVG DURATION</div>
                  <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--text)' }}>
                    {(traceStats.avg_duration_ms / 1000).toFixed(2)}s
                  </div>
                </div>
                <div style={{ background: 'var(--bg-surface)', border: '1px solid var(--border)', padding: '10px', borderRadius: '4px' }}>
                  <div style={{ fontSize: '9px', color: 'var(--text-dim)' }}>SUCCESS RATE</div>
                  <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--success)' }}>
                    {((traceStats.success_rate || 0) * 100).toFixed(0)}%
                  </div>
                </div>
                <div style={{ background: 'var(--bg-surface)', border: '1px solid var(--border)', padding: '10px', borderRadius: '4px' }}>
                  <div style={{ fontSize: '9px', color: 'var(--text-dim)' }}>TOTAL COST</div>
                  <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--purple)' }}>
                    ${(traceStats.total_cost || 0).toFixed(4)}
                  </div>
                </div>
              </div>
            )}

            {/* Vector Store & Workspace Indexing */}
            <div style={{ fontSize: '11px', color: 'var(--cyan)', fontWeight: 600, letterSpacing: '1px', marginBottom: '8px' }}>
              VECTOR MEMORY & RAG
            </div>
            <div
              style={{
                background: 'var(--bg-surface)',
                border: '1px solid var(--border)',
                borderRadius: '6px',
                padding: '14px',
                marginBottom: '16px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', marginBottom: '8px' }}>
                <span>Total Embeddings: <b style={{ color: 'var(--cyan)' }}>{vectorStats?.total_entries ?? 0}</b></span>
                <span>Embedding Engine: <b style={{ color: 'var(--text)' }}>{vectorStats?.embedding_model || 'MiniLM-L6-v2'}</b></span>
              </div>
              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <input
                  type="text"
                  className="settings-input"
                  style={{ flex: 1, padding: '6px 10px', fontSize: '11px' }}
                  placeholder="Target directory to index..."
                  value={indexDir}
                  onChange={(e) => setIndexDir(e.target.value)}
                />
                <button
                  className="btn-primary"
                  style={{ padding: '6px 16px', fontSize: '11px', whiteSpace: 'nowrap' }}
                  onClick={handleIndexDirectory}
                >
                  INDEX CODEBASE
                </button>
              </div>
              {indexStatus && (
                <div style={{ fontSize: '10px', color: 'var(--cyan)', marginTop: '6px' }}>{indexStatus}</div>
              )}
            </div>

            {/* Recent Execution Traces */}
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '8px' }}>
              RECENT EXECUTION TRACES
            </div>
            {traces.length === 0 ? (
              <div style={{ fontSize: '10px', color: 'var(--text-dim)', textAlign: 'center', padding: '12px' }}>
                No execution traces recorded yet. Traces will populate as you send commands.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                {traces.map((t) => (
                  <div
                    key={t.trace_id}
                    style={{
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border)',
                      borderRadius: '4px',
                      padding: '6px 10px',
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: '10px',
                    }}
                  >
                    <div style={{ maxWidth: '60%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      <span style={{ color: t.success ? 'var(--success)' : 'var(--error)' }}>
                        {t.success ? '✓' : '✗'}{' '}
                      </span>
                      <span style={{ color: 'var(--text)' }}>{t.user_input}</span>
                    </div>
                    <div style={{ color: 'var(--text-dim)', display: 'flex', gap: '10px' }}>
                      <span>{t.provider}/{t.model}</span>
                      <span>{(t.total_duration_ms / 1000).toFixed(1)}s</span>
                      <span>{t.total_tool_calls} tools</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="settings-footer" style={{ marginTop: '16px' }}>
          <button className="btn-primary" onClick={onClose}>
            CLOSE
          </button>
        </div>
      </div>
    </div>
  );
}
