import { useRef, useState } from 'react';
import { Download, FileText, Layers, Loader2, Network, Sparkles, X } from 'lucide-react';
import { useI18n } from '../../i18n';
import type { MessageKey } from '../../i18n/messages';
import { useGraphLibrary } from '../GraphWorkspace/graphLibrary';
import { useGenerateVocabulary, useImportVocabulary, type DraftConcept, type GenerationMode } from './queries';

const modes = {
  graph: { label: 'vocab.ai.graph', hint: 'vocab.ai.graphHint', icon: Network },
  text: { label: 'vocab.ai.text', hint: 'vocab.ai.hint', icon: FileText },
  hybrid: { label: 'vocab.ai.hybrid', hint: 'vocab.ai.hybridHint', icon: Layers },
} as const;
const modeIds = Object.keys(modes) as GenerationMode[];

const errorMessages = new Map<string, MessageKey>([
  ['llm_not_configured', 'vocab.ai.unconfigured'],
  ['topic_too_long', 'vocab.ai.tooLong'],
  ['invalid_vocabulary', 'vocab.ai.invalid'],
  ['llm_timeout', 'vocab.ai.timeout'],
  ['graph_empty', 'vocab.ai.emptyGraph'],
  ['no_graph_match', 'vocab.ai.noMatch'],
  ['graph_changed', 'vocab.ai.changed'],
]);

function ConceptPreview({ concepts, showSources }: { concepts: DraftConcept[]; showSources: boolean }) {
  const { t } = useI18n();
  return (
    <ul className="vocab-draft-tree">
      {concepts.map(({ label, definition, children, source }) => (
        <li key={label}>
          <strong>{label}</strong>
          {showSources && (
            <span className={`ws-pill ${source === 'graph' ? 'ws-pill--green' : 'ws-pill--amber'}`}>
              {t(source === 'graph' ? 'vocab.ai.graphTerm' : 'vocab.ai.aiTerm')}
            </span>
          )}
          <p>{definition}</p>
          {children.length > 0 && <ConceptPreview concepts={children} showSources={showSources} />}
        </li>
      ))}
    </ul>
  );
}

export function VocabularyGenerator({ onImported }: { onImported: (uri: string) => void }) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<GenerationMode>('hybrid');
  const graphs = useGraphLibrary();
  const activeGraph = graphs.data?.graphs?.find(graph => graph.id === graphs.data?.active_id);
  const [topic, setTopic] = useState('');
  const [imported, setImported] = useState('');
  const generation = useGenerateVocabulary();
  const draft = generation.data;
  const importer = useImportVocabulary(draft?.graph_id);
  const busy = generation.isPending || importer.isPending;
  const usesGraph = mode !== 'text';
  const graphChanged = Boolean(draft?.graph_id && draft.graph_id !== activeGraph?.id)
    || importer.error?.message === 'graph_changed';
  const canGenerate = usesGraph ? Boolean(activeGraph) && !graphs.isFetching : Boolean(topic.trim());

  function clearDraft() {
    generation.reset();
    importer.reset();
  }

  function refreshIfChanged(error: Error) {
    if (error.message === 'graph_changed') void graphs.refetch();
  }

  function generate() {
    importer.reset();
    generation.mutate({
      mode,
      graph_id: usesGraph ? activeGraph?.id : undefined,
      topic: mode === 'graph' ? undefined : topic.trim(),
    }, { onError: refreshIfChanged });
  }

  function confirmImport() {
    if (!draft || busy || graphChanged) return;
    const file = new File([draft.turtle], 'vocabulary.ttl', { type: 'text/turtle' });
    importer.mutate(file, {
      onError: refreshIfChanged,
      onSuccess: () => {
        onImported(draft.scheme_uri);
        setImported(draft.label);
        setTopic('');
        dialog.current?.close();
      },
    });
  }

  return (
    <>
      <button
        type="button"
        className="ws-btn ws-btn--primary"
        style={{ width: '100%', justifyContent: 'center', marginBottom: 10 }}
        onClick={() => { setImported(''); void graphs.refetch(); dialog.current?.showModal(); }}
      >
        <Sparkles size={15} /> {t('vocab.ai.open')}
      </button>
      {imported && <p role="status" className="ws-body">{t('vocab.ai.imported', { name: imported })}</p>}
      <dialog
        ref={dialog}
        className="vocab-generator"
        aria-labelledby="vocab-generator-title"
        onCancel={event => { if (importer.isPending) event.preventDefault(); }}
        onClose={clearDraft}
      >
        <header>
          <h2 id="vocab-generator-title"><Sparkles size={18} /> {t('vocab.ai.open')}</h2>
          <button type="button" className="ws-btn ws-btn--ghost" aria-label={t('vocab.ai.close')}
            disabled={importer.isPending} onClick={() => dialog.current?.close()}>
            <X size={16} />
          </button>
        </header>
        <fieldset className="vocab-modes" disabled={busy}>
          <legend className="ws-label">{t('vocab.ai.mode')}</legend>
          {modeIds.map(id => {
            const { label, icon: Icon } = modes[id];
            return (
              <label key={id}>
                <input type="radio" name="vocab-mode" value={id} checked={mode === id}
                  onChange={() => { setMode(id); clearDraft(); }} />
                <Icon size={15} /> {t(label)}
              </label>
            );
          })}
        </fieldset>
        {usesGraph && (
          <div className="vocab-active-graph">
            {activeGraph ? t('vocab.ai.current', { name: activeGraph.name })
              : t(graphs.isFetching ? 'graphs.loading' : 'vocab.ai.unavailable')}
          </div>
        )}
        {mode !== 'graph' && (
          <>
            <label htmlFor="vocab-topic" className="ws-label">
              {t(usesGraph ? 'vocab.ai.focus' : 'vocab.ai.topic')}
            </label>
            <textarea
              id="vocab-topic"
              className="ws-input"
              placeholder={t(usesGraph ? 'vocab.ai.focusPlaceholder' : 'vocab.ai.placeholder')}
              rows={3}
              maxLength={4000}
              value={topic}
              disabled={busy}
              onChange={event => {
                setTopic(event.target.value);
                if (!generation.isIdle || importer.isError) clearDraft();
              }}
            />
          </>
        )}
        <p className="ws-body">{t(modes[mode].hint)}</p>
        {draft && (
          <section className="vocab-draft">
            <header>
              <h3>{draft.label}</h3>
              <span className="ws-body">{draft.model}</span>
            </header>
            {usesGraph && <p className="ws-body">{t('vocab.ai.sources')}</p>}
            <ConceptPreview concepts={draft.concepts} showSources={usesGraph} />
          </section>
        )}
        {generation.error && (
          <p role="alert">{t(errorMessages.get(generation.error.message) ?? 'vocab.ai.failed')}</p>
        )}
        {(graphChanged || importer.isError) && (
          <p role="alert">{t(graphChanged ? 'vocab.ai.changed' : 'vocab.ai.importFailed')}</p>
        )}
        <footer aria-live="polite">
          <button type="button" className={`ws-btn ${draft ? 'ws-btn--ghost' : 'ws-btn--primary'}`}
            disabled={busy || !canGenerate} onClick={generate}>
            {generation.isPending && <Loader2 className="ws-spin" size={14} />}
            {t(generation.isPending ? 'vocab.ai.generating' : draft ? 'vocab.ai.regenerate' : 'vocab.ai.generate')}
          </button>
          {draft && (
            <>
              <a className="ws-btn ws-btn--ghost" download={`${draft.label}.ttl`}
                href={`data:text/turtle;charset=utf-8,${encodeURIComponent(draft.turtle)}`}>
                <Download size={14} /> {t('vocab.ai.download')}
              </a>
              <button type="button" className="ws-btn ws-btn--primary" disabled={busy || graphChanged} onClick={confirmImport}>
                {t(importer.isPending ? 'vocab.ai.importing' : 'vocab.ai.import')}
              </button>
            </>
          )}
        </footer>
      </dialog>
    </>
  );
}
