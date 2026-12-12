import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Loader2, PlugZap, Save, Trash2 } from "lucide-react";
import { useI18n } from "../../i18n";
import type { MessageKey } from "../../i18n/messages";

type ModelKind = "llm" | "embedding" | "rerank";

type ThinkingMode = "off" | "on" | "both";

type EndpointView = {
  base_url: string;
  model: string;
  has_api_key: boolean;
  configured: boolean;
  source: "saved" | "env" | "none";
  context_length?: number;
  thinking_mode?: ThinkingMode;
};

type SettingsView = Record<ModelKind, EndpointView>;

type Draft = { base_url: string; model: string; api_key: string; context_length: string; thinking_mode: ThinkingMode };

const defaultContextLength = "262144";
const defaultThinkingMode: ThinkingMode = "off";
const thinkingModes: ThinkingMode[] = ["off", "on", "both"];
const thinkingLabels: Record<ThinkingMode, MessageKey> = {
  off: "models.thinkingOff",
  on: "models.thinkingOn",
  both: "models.thinkingBoth",
};

function thinkingModeOf(value: string | undefined): ThinkingMode {
  return thinkingModes.find((mode) => mode === value) ?? defaultThinkingMode;
}

type ProbeResult = { ok: boolean; detail: string; latency_ms?: number };

type ActionId = "save" | "test" | "clear";

const modelCards: { kind: ModelKind; titleKey: MessageKey; hintKey: MessageKey; modelPlaceholder: string }[] = [
  { kind: "llm", titleKey: "models.llm", hintKey: "models.llmHint", modelPlaceholder: "qwen2.5-7b-instruct" },
  { kind: "embedding", titleKey: "models.embedding", hintKey: "models.embeddingHint", modelPlaceholder: "bge-m3" },
  { kind: "rerank", titleKey: "models.rerank", hintKey: "models.rerankHint", modelPlaceholder: "bge-reranker-v2-m3" },
];

const sourceLabels: Record<EndpointView["source"], MessageKey> = {
  saved: "models.sourceSaved",
  env: "models.sourceEnv",
  none: "models.sourceNone",
};

const emptyDraft: Draft = {
  base_url: "",
  model: "",
  api_key: "",
  context_length: defaultContextLength,
  thinking_mode: defaultThinkingMode,
};

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json() as { detail?: string };
    return body.detail || "Request failed";
  } catch {
    return "Request failed";
  }
}

function ModelCard({
  kind,
  titleKey,
  hintKey,
  modelPlaceholder,
  view,
  onSaved,
}: {
  kind: ModelKind;
  titleKey: MessageKey;
  hintKey: MessageKey;
  modelPlaceholder: string;
  view: EndpointView;
  onSaved: (next: SettingsView) => void;
}) {
  const { t } = useI18n();
  const [draft, setDraft] = useState<Draft>({
    ...emptyDraft,
    base_url: view.base_url,
    model: view.model,
    context_length: String(view.context_length ?? defaultContextLength),
    thinking_mode: thinkingModeOf(view.thinking_mode),
  });
  const [busy, setBusy] = useState<ActionId | null>(null);
  const [result, setResult] = useState<ProbeResult | null>(null);

  useEffect(() => {
    setDraft({
      base_url: view.base_url,
      model: view.model,
      api_key: "",
      context_length: String(view.context_length ?? defaultContextLength),
      thinking_mode: thinkingModeOf(view.thinking_mode),
    });
  }, [view.base_url, view.model, view.context_length, view.thinking_mode]);

  const payload = () => ({
    base_url: draft.base_url,
    model: draft.model,
    api_key: draft.api_key ? draft.api_key : null,
    ...(kind === "llm"
      ? { context_length: Number(draft.context_length), thinking_mode: draft.thinking_mode }
      : {}),
  });

  const requests: Record<ActionId, () => Promise<void>> = {
    save: async () => {
      const response = await fetch(`/api/settings/models/${kind}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload()),
      });
      if (!response.ok) throw new Error(await readError(response));
      onSaved(await response.json() as SettingsView);
      setResult({ ok: true, detail: t("models.saved") });
    },
    test: async () => {
      const response = await fetch(`/api/settings/models/${kind}/test`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload()),
      });
      if (!response.ok) throw new Error(await readError(response));
      setResult(await response.json() as ProbeResult);
    },
    clear: async () => {
      const response = await fetch(`/api/settings/models/${kind}`, { method: "DELETE" });
      if (!response.ok) throw new Error(await readError(response));
      onSaved(await response.json() as SettingsView);
      setResult({ ok: true, detail: t("models.cleared") });
    },
  };

  async function run(action: ActionId) {
    setBusy(action);
    setResult(null);
    try {
      await requests[action]();
    } catch (reason: unknown) {
      setResult({ ok: false, detail: reason instanceof Error ? reason.message : "Request failed" });
    } finally {
      setBusy(null);
    }
  }

  const actions: { id: ActionId; labelKey: MessageKey; icon: typeof Save; className: string }[] = [
    { id: "test", labelKey: "models.test", icon: PlugZap, className: "ws-btn ws-btn--ghost" },
    { id: "clear", labelKey: "models.clear", icon: Trash2, className: "ws-btn ws-btn--ghost" },
    { id: "save", labelKey: "models.save", icon: Save, className: "ws-btn ws-btn--primary" },
  ];

  const fields: { key: "base_url" | "model" | "api_key" | "context_length"; labelKey: MessageKey; hintKey?: MessageKey; placeholder: string; type: string }[] = [
    { key: "base_url", labelKey: "models.baseUrl", placeholder: "http://host.docker.internal:8000/v1", type: "text" },
    { key: "model", labelKey: "models.model", placeholder: modelPlaceholder, type: "text" },
    ...(kind === "llm"
      ? [{
        key: "context_length" as const,
        labelKey: "models.contextLength" as const,
        hintKey: "models.contextLengthHint" as const,
        placeholder: defaultContextLength,
        type: "number",
      }]
      : []),
    {
      key: "api_key",
      labelKey: "models.apiKey",
      placeholder: view.has_api_key ? t("models.apiKeyKept") : t("models.apiKeyOptional"),
      type: "password",
    },
  ];

  return (
    <section className="ws-card" style={{ padding: 18, display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <h3 className="ws-title" style={{ fontSize: 15, flex: 1 }}>{t(titleKey)}</h3>
        <span className="ws-pill ws-pill--mono">{t(sourceLabels[view.source])}</span>
        {view.configured
          ? <CheckCircle2 size={15} color="var(--ws-green)" />
          : <AlertCircle size={15} color="var(--ws-text-muted)" />}
      </div>
      <div className="ws-body" style={{ fontSize: 12 }}>{t(hintKey)}</div>
      {[
        ...fields.filter((field) => field.key !== "api_key"),
        ...(kind === "llm" ? [{ key: "thinking_mode" as const }] : []),
        ...fields.filter((field) => field.key === "api_key"),
      ].map((field) => field.key === "thinking_mode" ? (
        <label key={field.key} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="ws-body" style={{ fontSize: 11 }}>{t("models.thinkingMode")}</span>
          <select
            className="ws-input"
            value={draft.thinking_mode}
            onChange={(event) => setDraft((current) => ({ ...current, thinking_mode: thinkingModeOf(event.target.value) }))}
          >
            {thinkingModes.map((mode) => (
              <option key={mode} value={mode}>{t(thinkingLabels[mode])}</option>
            ))}
          </select>
          <span className="ws-body" style={{ fontSize: 11 }}>{t("models.thinkingModeHint")}</span>
        </label>
      ) : (
        <label key={field.key} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="ws-body" style={{ fontSize: 11 }}>{t(field.labelKey)}</span>
          <input
            className="ws-input"
            type={field.type}
            autoComplete="off"
            min={field.type === "number" ? 1024 : undefined}
            max={field.type === "number" ? 1048576 : undefined}
            step={field.type === "number" ? 1 : undefined}
            value={draft[field.key]}
            placeholder={field.placeholder}
            onChange={(event) => setDraft((current) => ({ ...current, [field.key]: event.target.value }))}
          />
          {field.hintKey ? <span className="ws-body" style={{ fontSize: 11 }}>{t(field.hintKey)}</span> : null}
        </label>
      ))}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        {actions.map(({ id, labelKey, icon: Icon, className }) => (
          <button key={id} className={className} disabled={busy !== null} onClick={() => void run(id)}>
            {busy === id ? <Loader2 size={14} className="ws-spin" /> : <Icon size={14} />}
            {t(labelKey)}
          </button>
        ))}
      </div>
      {result ? (
        <div style={{ display: "flex", gap: 8, fontSize: 12, color: result.ok ? "var(--ws-green)" : "var(--ws-red)" }}>
          {result.ok ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
          <span style={{ wordBreak: "break-all" }}>
            {result.detail}
            {result.latency_ms !== undefined ? ` · ${result.latency_ms} ms` : ""}
          </span>
        </div>
      ) : null}
    </section>
  );
}

type CubeView = {
  base_url: string;
  has_api_secret: boolean;
  configured: boolean;
  source: EndpointView["source"];
};

function CubeCard({ view, onSaved }: { view: CubeView; onSaved: (next: CubeView) => void }) {
  const { t } = useI18n();
  const [draft, setDraft] = useState({ base_url: view.base_url, api_secret: "" });
  const [busy, setBusy] = useState<ActionId | null>(null);
  const [result, setResult] = useState<ProbeResult | null>(null);

  useEffect(() => {
    setDraft({ base_url: view.base_url, api_secret: "" });
  }, [view.base_url]);

  const body = () => JSON.stringify({ base_url: draft.base_url, api_secret: draft.api_secret ? draft.api_secret : null });

  const requests: Record<ActionId, () => Promise<void>> = {
    save: async () => {
      const response = await fetch("/api/settings/cube", { method: "PUT", headers: { "Content-Type": "application/json" }, body: body() });
      if (!response.ok) throw new Error(await readError(response));
      onSaved(await response.json() as CubeView);
      setResult({ ok: true, detail: t("models.saved") });
    },
    test: async () => {
      const response = await fetch("/api/settings/cube/test", { method: "POST", headers: { "Content-Type": "application/json" }, body: body() });
      if (!response.ok) throw new Error(await readError(response));
      setResult(await response.json() as ProbeResult);
    },
    clear: async () => {
      const response = await fetch("/api/settings/cube", { method: "DELETE" });
      if (!response.ok) throw new Error(await readError(response));
      onSaved(await response.json() as CubeView);
      setResult({ ok: true, detail: t("models.cleared") });
    },
  };

  async function run(action: ActionId) {
    setBusy(action);
    setResult(null);
    try {
      await requests[action]();
    } catch (reason: unknown) {
      setResult({ ok: false, detail: reason instanceof Error ? reason.message : "Request failed" });
    } finally {
      setBusy(null);
    }
  }

  const actions: { id: ActionId; labelKey: MessageKey; icon: typeof Save; className: string }[] = [
    { id: "test", labelKey: "models.test", icon: PlugZap, className: "ws-btn ws-btn--ghost" },
    { id: "clear", labelKey: "models.clear", icon: Trash2, className: "ws-btn ws-btn--ghost" },
    { id: "save", labelKey: "models.save", icon: Save, className: "ws-btn ws-btn--primary" },
  ];

  const fields: { key: "base_url" | "api_secret"; labelKey: MessageKey; placeholder: string; type: string }[] = [
    { key: "base_url", labelKey: "models.baseUrl", placeholder: "http://host.docker.internal:4000", type: "text" },
    {
      key: "api_secret",
      labelKey: "models.cubeSecret",
      placeholder: view.has_api_secret ? t("models.cubeSecretKept") : t("models.cubeSecretPlaceholder"),
      type: "password",
    },
  ];

  return (
    <section className="ws-card" style={{ padding: 18, display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <h3 className="ws-title" style={{ fontSize: 15, flex: 1 }}>{t("models.cube")}</h3>
        <span className="ws-pill ws-pill--mono">{t(sourceLabels[view.source])}</span>
        {view.configured
          ? <CheckCircle2 size={15} color="var(--ws-green)" />
          : <AlertCircle size={15} color="var(--ws-text-muted)" />}
      </div>
      <div className="ws-body" style={{ fontSize: 12 }}>{t("models.cubeHint")}</div>
      {fields.map((field) => (
        <label key={field.key} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="ws-body" style={{ fontSize: 11 }}>{t(field.labelKey)}</span>
          <input
            className="ws-input"
            type={field.type}
            autoComplete="off"
            value={draft[field.key]}
            placeholder={field.placeholder}
            onChange={(event) => setDraft((current) => ({ ...current, [field.key]: event.target.value }))}
          />
        </label>
      ))}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        {actions.map(({ id, labelKey, icon: Icon, className }) => (
          <button key={id} className={className} disabled={busy !== null} onClick={() => void run(id)}>
            {busy === id ? <Loader2 size={14} className="ws-spin" /> : <Icon size={14} />}
            {t(labelKey)}
          </button>
        ))}
      </div>
      {result ? (
        <div style={{ display: "flex", gap: 8, fontSize: 12, color: result.ok ? "var(--ws-green)" : "var(--ws-red)" }}>
          {result.ok ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
          <span style={{ wordBreak: "break-all" }}>
            {result.detail}
            {result.latency_ms !== undefined ? ` · ${result.latency_ms} ms` : ""}
          </span>
        </div>
      ) : null}
    </section>
  );
}

async function readJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<T>;
}

export function ModelSettingsWorkspace() {
  const { t } = useI18n();
  const [settings, setSettings] = useState<SettingsView | null>(null);
  const [cube, setCube] = useState<CubeView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const fail = (reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : "Request failed");
    };
    void readJson<SettingsView>("/api/settings/models")
      .then((view) => {
        if (active) setSettings(view);
      })
      .catch(fail);
    void readJson<CubeView>("/api/settings/cube")
      .then((view) => {
        if (active) setCube(view);
      })
      .catch(fail);
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="ws-page">
      <div className="ws-scroll" style={{ padding: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 16, maxWidth: 760 }}>
          <div className="ws-body">{t("models.intro")}</div>
          {error ? (
            <div style={{ display: "flex", gap: 8, color: "var(--ws-red)", fontSize: 12 }}>
              <AlertCircle size={14} />
              <span>{error}</span>
            </div>
          ) : null}
          {settings
            ? modelCards.map((card) => (
              <ModelCard key={card.kind} {...card} view={settings[card.kind]} onSaved={setSettings} />
            ))
            : null}
          {cube ? <CubeCard view={cube} onSaved={setCube} /> : null}
        </div>
      </div>
    </div>
  );
}
