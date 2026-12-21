/* ── Agent State ─────────────────────────────────────────────── */

export type AronState =
  | 'IDLE'
  | 'LISTENING'
  | 'UNDERSTANDING'
  | 'THINKING'
  | 'EXECUTING'
  | 'SPEAKING'
  | 'SUCCESS'
  | 'WARNING'
  | 'ERROR'
  | 'OFFLINE';

/* ── Message Types ─────────────────────────────────────────── */

export interface WsMessage {
  type: 'message' | 'confirm' | 'ping' | 'stop';
  content?: string;
  session_id?: string;
  preset?: string;
  /** Opaque server-issued confirmation token. This is the ONLY thing that
   * identifies which pending action a 'confirm' message approves/denies —
   * plugin_name/action_name/parameters are never sent back to the server,
   * because the server never trusts them for that purpose. */
  token?: string;
  approved?: boolean;
}

export interface WsResponse {
  type:
    | 'response'
    | 'confirm_request'
    | 'error'
    | 'status'
    | 'pong'
    | 'state_changed'
    | 'tts_audio'
    | 'transcription'
    | 'stream_start'
    | 'stream_token'
    | 'stream_end';
  content: string;
  data?: string;
  format?: string;
  session_id?: string;
  actions?: ActionResult[];
  provider?: string;
  model?: string;
  preset?: string;
  token?: string;
  plugin_name?: string;
  action_name?: string;
  parameters?: Record<string, unknown>;
  risk_tier?: number;
  action_description?: string;
  state?: AronState;
}

export interface ActionResult {
  status: 'success' | 'error' | 'blocked' | 'confirm_required' | 'cancelled' | 'rate_limited';
  message: string;
  result?: unknown;
  risk_tier: number;
  token?: string;
  plugin_name?: string;
  action_name?: string;
  parameters?: Record<string, unknown>;
  action_description?: string;
}

/* ── Chat Types ───────────────────────────────────────────── */

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: Date;
  actions?: ActionResult[];
  provider?: string;
  model?: string;
  preset?: string;
  isStreaming?: boolean;
}

export interface ConfirmRequest {
  session_id: string;
  /** Send this back — and only this — to approve/deny. */
  token: string;
  plugin_name: string;
  action_name: string;
  parameters: Record<string, unknown>;
  risk_tier: number;
  message: string;
  action_description: string;
}

/* ── Settings Types ───────────────────────────────────────── */

export type ProviderType = 'groq' | 'openai' | 'ollama' | 'anthropic' | 'gemini';

export interface AppSettings {
  primaryProvider: ProviderType;
  fallbackProvider: ProviderType;
  groqApiKey: string;
  openaiApiKey: string;
  anthropicApiKey: string;
  geminiApiKey: string;
  ollamaBaseUrl: string;
  ollamaModel: string;
  preferLocal: boolean;
  activePreset: string;
  backendUrl: string;
}

export const DEFAULT_SETTINGS: AppSettings = {
  primaryProvider: 'groq',
  fallbackProvider: 'openai',
  groqApiKey: '',
  openaiApiKey: '',
  anthropicApiKey: '',
  geminiApiKey: '',
  ollamaBaseUrl: 'http://localhost:11434',
  ollamaModel: 'llama3.1:8b',
  preferLocal: false,
  activePreset: 'general',
  backendUrl: 'ws://127.0.0.1:8420',
};

/* ── OpenJarvis Intelligence Types ───────────────────────── */

export interface HardwareProfile {
  gpu_available: boolean;
  gpu_name: string;
  gpu_vram_gb: number;
  gpu_driver: string;
  ram_gb: number;
  cpu_cores: number;
  cpu_name: string;
  recommended_quantization: string;
  recommended_max_params: string;
}

export interface ModelCatalogItem {
  id: string;
  name: string;
  provider: string;
  parameter_count: string;
  context_length: number;
  supports_tools: boolean;
  supports_vision: boolean;
  is_local: boolean;
  speed_tier: string;
  cost_per_1k_input: number;
  cost_per_1k_output: number;
  capabilities: string[];
}

export interface AgentPresetItem {
  name: string;
  display_name: string;
  description: string;
  speed_priority: string;
  max_steps: number;
  tags: string[];
}

export interface MCPServerInfo {
  name: string;
  tool_count: number;
  tools: { name: string; description: string }[];
}

export interface TraceStats {
  total_traces: number;
  avg_duration_ms: number;
  total_tokens: number;
  total_cost: number;
  success_rate: number;
  avg_tool_calls: number;
}

export interface TraceItem {
  trace_id: string;
  session_id: string;
  created_at: string;
  user_input: string;
  task_type: string;
  provider: string;
  model: string;
  is_local: number;
  total_tool_calls: number;
  tools_used: string;
  success: number;
  error_message: string;
  total_duration_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface VectorStats {
  total_entries: number;
  with_embeddings: number;
  by_source: Record<string, number>;
  embedding_model: string;
}

/* ── Plugin Types ─────────────────────────────────────────── */

export interface PluginInfo {
  name: string;
  display_name: string;
  description: string;
  version: string;
  risk_tier: number;
  actions: {
    name: string;
    description: string;
    risk_tier: number;
  }[];
}

/* ── Audit Types ──────────────────────────────────────────── */

export interface AuditEntry {
  id: number;
  plugin_name: string;
  action_name: string;
  parameters: Record<string, unknown>;
  result: unknown;
  risk_tier: number;
  status: string;
  error_message?: string;
  duration_ms?: number;
  created_at: string;
}

/* ── System Metrics ───────────────────────────────────────── */

export interface SystemMetrics {
  cpu: number;
  memory: number;
  disk?: number;
  network?: boolean;
}
