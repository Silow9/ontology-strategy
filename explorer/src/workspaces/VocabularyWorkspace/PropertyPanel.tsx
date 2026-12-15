/**
 * Detail panel for a selected SKOS concept.
 * The same panel edits the preferred label, aliases, definition, notation,
 * and broader concept, and can add or delete concepts in the active scheme.
 */
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import type { MessageKey } from '../../i18n/messages';
import { useI18n } from '../../i18n';
import {
  useConceptHierarchy,
  useCreateConcept,
  useDeleteConcept,
  useUpdateConcept,
} from './queries';
import type { ConceptNode } from './types';

interface PropertyPanelProps {
  concept: ConceptNode | null;
  schemeUri?: string;
  onSelectConcept: (concept: ConceptNode | null) => void;
}

type Mode = 'view' | 'edit' | 'create' | 'confirmDelete';

interface Draft {
  pref_label: string;
  description: string;
  notation: string;
  alt_labels: string;
  parent_uri: string;
}

interface PanelAction {
  id: string;
  label: string;
  className: string;
  disabled: boolean;
  run: () => void;
}

const emptyDraft: Draft = {
  pref_label: '',
  description: '',
  notation: '',
  alt_labels: '',
  parent_uri: '',
};

const errorText = new Map<string, MessageKey>([
  ['label_required', 'vocab.labelRequired'],
  ['invalid_parent', 'vocab.invalidParent'],
  ['concept_not_found', 'vocab.missing'],
  ['scheme_not_found', 'vocab.missing'],
  ['concept_not_in_scheme', 'vocab.notInScheme'],
  ['not_a_concept', 'vocab.notInScheme'],
  ['save_failed', 'vocab.saveFailed'],
  ['delete_failed', 'vocab.deleteFailed'],
  ['create_failed', 'vocab.createFailed'],
]);

function draftFrom(concept: ConceptNode): Draft {
  return {
    pref_label: concept.pref_label,
    description: concept.description || '',
    notation: concept.notation || '',
    alt_labels: (concept.alt_labels || []).join('\n'),
    parent_uri: concept.parent_uri || '',
  };
}

function altList(value: string): string[] {
  const labels: string[] = [];
  for (const line of value.split(/\n+/)) {
    const label = line.trim();
    if (label && !labels.includes(label)) labels.push(label);
  }
  return labels;
}

function flatten(nodes: ConceptNode[], depth = 0, rows: { uri: string; label: string; depth: number }[] = []) {
  for (const node of nodes) {
    rows.push({ uri: node.uri, label: node.pref_label, depth });
    if (node.children?.length) flatten(node.children, depth + 1, rows);
  }
  return rows;
}

function findNode(nodes: ConceptNode[], uri: string): ConceptNode | undefined {
  for (const node of nodes) {
    if (node.uri === uri) return node;
    const nested = node.children?.length ? findNode(node.children, uri) : undefined;
    if (nested) return nested;
  }
  return undefined;
}

function blockTree(node: ConceptNode | undefined, blocked: Set<string>) {
  if (!node) return;
  blocked.add(node.uri);
  node.children?.forEach((child) => blockTree(child, blocked));
}

export function PropertyPanel({ concept, schemeUri, onSelectConcept }: PropertyPanelProps) {
  const { t } = useI18n();
  const scheme = concept?.scheme_uri || schemeUri;
  const hierarchy = useConceptHierarchy(scheme);
  const updateConcept = useUpdateConcept(scheme);
  const createConcept = useCreateConcept(scheme);
  const deleteConcept = useDeleteConcept(scheme);
  const [mode, setMode] = useState<Mode>('view');
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [error, setError] = useState('');
  const busy = updateConcept.isPending || createConcept.isPending || deleteConcept.isPending;

  useEffect(() => {
    setMode('view');
    setError('');
    setDraft(concept ? draftFrom(concept) : emptyDraft);
  }, [concept?.uri, scheme]);

  function explain(code: string, fallback: MessageKey) {
    const key = errorText.get(code);
    return t(key || fallback);
  }

  function fail(err: unknown, fallback: MessageKey) {
    const code = err instanceof Error ? err.message : fallback;
    setError(explain(code, fallback));
  }

  async function save() {
    if (!concept || !scheme) return;
    setError('');
    try {
      const saved = await updateConcept.mutateAsync({
        uri: concept.uri,
        scheme_uri: scheme,
        pref_label: draft.pref_label,
        description: draft.description,
        notation: draft.notation,
        alt_labels: altList(draft.alt_labels),
        parent_uri: draft.parent_uri || null,
      });
      onSelectConcept({ ...concept, ...saved, children: concept.children });
      setMode('view');
    } catch (err) {
      fail(err, 'vocab.saveFailed');
    }
  }

  async function create() {
    if (!scheme) return;
    setError('');
    try {
      const created = await createConcept.mutateAsync({
        scheme_uri: scheme,
        pref_label: draft.pref_label,
        description: draft.description,
        notation: draft.notation,
        alt_labels: altList(draft.alt_labels),
        parent_uri: concept?.uri || null,
      });
      onSelectConcept({ ...created, children: null });
      setMode('view');
    } catch (err) {
      fail(err, 'vocab.createFailed');
    }
  }

  async function remove() {
    if (!concept) return;
    setError('');
    try {
      await deleteConcept.mutateAsync(concept.uri);
      onSelectConcept(null);
      setMode('view');
    } catch (err) {
      fail(err, 'vocab.deleteFailed');
    }
  }

  function cancel() {
    setError('');
    setDraft(concept ? draftFrom(concept) : emptyDraft);
    setMode('view');
  }

  const blocked = new Set<string>();
  if (concept) blockTree(findNode(hierarchy.data || [], concept.uri) || concept, blocked);
  const parents = flatten(hierarchy.data || []).filter((row) => !blocked.has(row.uri));

  const saveAction: PanelAction = {
    id: 'save',
    label: busy ? t('vocab.saving') : t('vocab.save'),
    className: 'ws-btn ws-btn--primary',
    disabled: busy,
    run: save,
  };
  const createAction: PanelAction = {
    id: 'create',
    label: busy ? t('vocab.creating') : t('vocab.create'),
    className: 'ws-btn ws-btn--primary',
    disabled: busy,
    run: create,
  };
  const cancelAction: PanelAction = {
    id: 'cancel',
    label: t('vocab.cancel'),
    className: 'ws-btn ws-btn--ghost',
    disabled: busy,
    run: cancel,
  };
  const confirmAction: PanelAction = {
    id: 'confirm-delete',
    label: busy ? t('vocab.deleting') : t('vocab.delete'),
    className: 'ws-btn ws-btn--danger',
    disabled: busy,
    run: remove,
  };
  const viewActions: PanelAction[] = [
    {
      id: 'edit',
      label: t('vocab.edit'),
      className: 'ws-btn ws-btn--primary',
      disabled: busy,
      run: () => {
        if (!concept) return;
        setDraft(draftFrom(concept));
        setError('');
        setMode('edit');
      },
    },
    {
      id: 'add',
      label: t('vocab.addNarrower'),
      className: 'ws-btn ws-btn--ghost',
      disabled: busy || !scheme,
      run: () => {
        setDraft(emptyDraft);
        setError('');
        setMode('create');
      },
    },
    {
      id: 'delete',
      label: t('vocab.delete'),
      className: 'ws-btn ws-btn--danger',
      disabled: busy,
      run: () => {
        setError('');
        setMode('confirmDelete');
      },
    },
  ];
  const rootAction: PanelAction = {
    id: 'add-root',
    label: t('vocab.addRoot'),
    className: 'ws-btn ws-btn--primary',
    disabled: busy || !scheme,
    run: () => {
      setDraft(emptyDraft);
      setError('');
      setMode('create');
    },
  };
  const actionQueues: Record<Mode, PanelAction[]> = {
    edit: [saveAction, cancelAction],
    create: [createAction, cancelAction],
    confirmDelete: [confirmAction, cancelAction],
    view: concept ? viewActions : scheme ? [rootAction] : [],
  };
  const actions = actionQueues[mode];

  function submit(event: FormEvent) {
    event.preventDefault();
    actions.find((action) => action.id === 'save' || action.id === 'create')?.run();
  }

  if (!concept && mode !== 'create') {
    return (
      <div style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center',
        justifyContent: 'center', height: '100%', color: '#8b949e',
        textAlign: 'center', padding: 40, gap: 16,
      }}>
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"
          strokeLinejoin="round" style={{ opacity: 0.4 }}>
          <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20" />
        </svg>
        <div>
          <p style={{ fontSize: 15, fontWeight: 500, marginBottom: 4 }}>{t('vocab.noneSelected')}</p>
          <p style={{ fontSize: 13 }}>{t('vocab.noneHelp')}</p>
        </div>
        <ActionRow actions={actions} />
      </div>
    );
  }

  const title = mode === 'create'
    ? (concept ? t('vocab.addNarrower') : t('vocab.addRoot'))
    : concept?.pref_label;

  return (
    <form onSubmit={submit} style={{ padding: 28, overflowY: 'auto', height: '100%' }}>
      <div style={{ borderBottom: '1px solid rgba(88,166,255,0.2)', paddingBottom: 20, marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
          <span style={{
            display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
            background: '#d2a8ff', boxShadow: '0 0 8px rgba(210,168,255,0.6)',
          }} />
          <span style={{ color: '#d2a8ff', fontSize: 12, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
            {t('vocab.kicker')}
          </span>
        </div>
        <h2 style={{ margin: '0 0 16px', color: '#fff', fontSize: 22, fontWeight: 700, wordBreak: 'break-word' }}>
          {title}
        </h2>
        <ActionRow actions={actions} />
      </div>

      {error ? <p role="alert" style={{ color: '#ff7b72', fontSize: 13, marginTop: 0 }}>{error}</p> : null}
      {mode === 'confirmDelete' ? (
        <p style={{ color: '#c9d1d9', fontSize: 14 }}>{t('vocab.deleteAsk')}</p>
      ) : null}

      {mode === 'edit' || mode === 'create' ? (
        <fieldset disabled={busy} style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
          <Field label={t('vocab.prefLabel')} htmlFor="vocab-pref-label">
            <input
              id="vocab-pref-label"
              className="ws-input"
              value={draft.pref_label}
              onChange={(event) => setDraft({ ...draft, pref_label: event.target.value })}
            />
          </Field>
          <Field label={t('summary.description')} htmlFor="vocab-description">
            <textarea
              id="vocab-description"
              className="ws-input"
              rows={4}
              value={draft.description}
              onChange={(event) => setDraft({ ...draft, description: event.target.value })}
            />
          </Field>
          <Field label={t('vocab.notation')} htmlFor="vocab-notation">
            <input
              id="vocab-notation"
              className="ws-input"
              value={draft.notation}
              onChange={(event) => setDraft({ ...draft, notation: event.target.value })}
            />
          </Field>
          <Field label={t('summary.altLabels')} htmlFor="vocab-alt-labels" hint={t('vocab.altHint')}>
            <textarea
              id="vocab-alt-labels"
              className="ws-input"
              rows={3}
              value={draft.alt_labels}
              onChange={(event) => setDraft({ ...draft, alt_labels: event.target.value })}
            />
          </Field>
          {mode === 'edit' ? (
            <Field label={t('vocab.parent')} htmlFor="vocab-parent">
              <select
                id="vocab-parent"
                className="ws-input"
                value={draft.parent_uri}
                onChange={(event) => setDraft({ ...draft, parent_uri: event.target.value })}
              >
                <option value="">{t('vocab.parentRoot')}</option>
                {parents.map((row) => (
                  <option key={row.uri} value={row.uri}>
                    {`${'\u3000'.repeat(row.depth)}${row.label}`}
                  </option>
                ))}
              </select>
            </Field>
          ) : (
            <p style={{ color: '#8b949e', fontSize: 13 }}>
              {t('vocab.placedUnder', { name: concept?.pref_label || t('vocab.parentRoot') })}
            </p>
          )}
        </fieldset>
      ) : concept ? (
        <ConceptDetails concept={concept} />
      ) : null}
    </form>
  );
}

function ActionRow({ actions }: { actions: PanelAction[] }) {
  if (actions.length === 0) return null;
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
      {actions.map((action) => (
        <button
          key={action.id}
          type="button"
          className={action.className}
          disabled={action.disabled}
          onClick={action.run}
        >
          {action.label}
        </button>
      ))}
    </div>
  );
}

function Field({
  label,
  htmlFor,
  hint,
  children,
}: {
  label: string;
  htmlFor: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label htmlFor={htmlFor} style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 14 }}>
      <span style={{ color: '#8b949e', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
        {label}
      </span>
      {children}
      {hint ? <span style={{ color: '#6e7681', fontSize: 12 }}>{hint}</span> : null}
    </label>
  );
}

function ConceptDetails({ concept }: { concept: ConceptNode }) {
  const { t } = useI18n();
  return (
    <>
      {concept.description ? (
        <p className="ws-body" style={{ marginBottom: 20, overflowWrap: 'anywhere' }}>
          {concept.description}
        </p>
      ) : null}
      {concept.notation ? (
        <p className="ws-body" style={{ marginBottom: 20 }}>{t('summary.notation', { value: concept.notation })}</p>
      ) : null}
      <div style={{
        marginBottom: 20, padding: '8px 14px',
        background: 'rgba(88,166,255,0.08)',
        border: '1px solid rgba(88,166,255,0.2)',
        borderRadius: 6, fontSize: 13, color: '#79c0ff',
        fontFamily: "'JetBrains Mono', monospace",
        wordBreak: 'break-all',
      }}>
        {concept.uri}
      </div>
      {concept.alt_labels && concept.alt_labels.length > 0 ? (
        <section style={{ marginBottom: 24 }}>
          <h4 style={{
            color: '#8b949e', fontSize: 12, textTransform: 'uppercase',
            letterSpacing: '0.08em', marginBottom: 10,
          }}>
            {t('summary.altLabels')}
          </h4>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {concept.alt_labels.map((label) => (
              <span key={label} style={{
                background: '#21262d', color: '#c9d1d9',
                padding: '4px 10px', borderRadius: 4, fontSize: 13,
                border: '1px solid rgba(255,255,255,0.06)',
              }}>
                {label}
              </span>
            ))}
          </div>
        </section>
      ) : null}
      <section style={{
        background: 'rgba(0,0,0,0.2)', padding: 16, borderRadius: 8,
        border: '1px solid rgba(255,255,255,0.05)',
      }}>
        <h4 style={{
          color: '#8b949e', fontSize: 12, textTransform: 'uppercase',
          letterSpacing: '0.08em', marginBottom: 10,
        }}>
          {t('vocab.narrower')}
        </h4>
        {concept.children && concept.children.length > 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {concept.children.map((child) => (
              <span key={child.uri} style={{
                color: '#c9d1d9', fontSize: 13, padding: '6px 10px',
                background: 'rgba(88,166,255,0.06)', borderRadius: 4,
                border: '1px solid rgba(88,166,255,0.12)',
              }}>
                {child.pref_label}
              </span>
            ))}
          </div>
        ) : (
          <p style={{ margin: 0, color: '#484f58', fontStyle: 'italic', fontSize: 13 }}>
            {t('vocab.leaf')}
          </p>
        )}
      </section>
    </>
  );
}
