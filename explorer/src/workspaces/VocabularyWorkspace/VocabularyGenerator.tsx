import { useEffect, useRef, useState } from 'react';
import { Download, FileText, Layers, Loader2, Network, Sparkles, X } from 'lucide-react';
import { useI18n } from '../../i18n';
import type { MessageKey } from '../../i18n/messages';
import { useGraphLibrary } from '../GraphWorkspace/graphLibrary';
import {
  useGenerateVocabulary, useImportVocabulary, useResumeVocabularyJob, useVocabularyJob,
  VOCABULARY_JOB_STORAGE_KEY, type DraftConcept, type GenerationMode, type GenerationSize,
} from './queries';

const modes = {
  graph: { label: 'vocab.ai.graph', hint: 'vocab.ai.graphHint', icon: Network },
  text: { label: 'vocab.ai.text', hint: 'vocab.ai.hint', icon: FileText },
  hybrid: { label: 'vocab.ai.hybrid', hint: 'vocab.ai.hybridHint', icon: Layers },
} as const;
const modeIds = Object.keys(modes) as GenerationMode[];
const sizes = {
  compact: { min: 10, max: 20 },
  standard: { min: 30, max: 50 },
  detailed: { min: 50, max: 100 },
  full: null,
} as const;
const sizeIds = Object.keys(sizes) as GenerationSize[];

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
  const { locale, t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<GenerationMode>('hybrid');
  const [size, setSize] = useState<GenerationSize>('standard');
  const target = sizes[size];
  const graphs = useGraphLibrary();
  const activeGraph = graphs.data?.graphs?.find(graph => graph.id === graphs.data?.active_id);
  const [topic, setTopic] = useState('');
  const [imported, setImported] = useState('');
  const [jobId, setJobId] = useState<string | null>(() => window.sessionStorage.getItem(VOCABULARY_JOB_STORAGE_KEY));
  const generation = useGenerateVocabulary();
  const jobQuery = useVocabularyJob(jobId);
  const job = jobQuery.data ?? null;
  const draft = job?.status === 'complete' ? job.draft : null;
  const resumeJob = useResumeVocabularyJob();
  const importer = useImportVocabulary(draft?.graph_id);
  const running = generation.isPending || resumeJob.isPending || job?.status === 'running';
  const busy = running || importer.isPending;
  const usesGraph = mode !== 'text';
  const graphChanged = Boolean(draft?.graph_id && draft.graph_id !== activeGraph?.id)
    || importer.error?.message === 'graph_changed';
  const canGenerate = usesGraph ? Boolean(activeGraph) && !graphs.isFetching : Boolean(topic.trim());
  const failure = job?.status === 'failed' ? job.error : generation.error?.message;

  useEffect(() => {
    if (jobQuery.isError) setJobId(null);
  }, [jobQuery.isError]);

  function clearDraft() {
    generation.reset();
    importer.reset();
    setJobId(null);
    window.sessionStorage.removeItem(VOCABULARY_JOB_STORAGE_KEY);
  }

  function refreshIfChanged(error: Error) {
    if (error.message === 'graph_changed') void graphs.refetch();
  }

  function generate() {
    importer.reset();
    generation.mutate({
      mode,
      size,
      locale,
      graph_id: usesGraph ? activeGraph?.id : undefined,
      topic: mode === 'graph' ? undefined : topic.trim(),
    }, { onError: refreshIfChanged, onSuccess: started => setJobId(started.job_id) });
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
        onClose={() => importer.reset()}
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
                  onChange={() => {
                    setMode(id);
                    if (id === 'text' && size === 'full') setSize('standard');
                    clearDraft();
                  }} />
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
        <fieldset className="vocab-modes vocab-sizes" disabled={busy}>
          <legend className="ws-label">{t('vocab.ai.size')}</legend>
          {sizeIds.filter(id => usesGraph || id !== 'full').map(id => (
            <label key={id}>
              <input type="radio" name="vocab-size" value={id} checked={size === id}
                onChange={() => { setSize(id); clearDraft(); }} />
              {t(`vocab.ai.${id}`)}
              <small>{sizes[id] ? t('vocab.ai.range', sizes[id]) : t('vocab.ai.allCandidates')}</small>
            </label>
          ))}
        </fieldset>
        {size === 'full' && <p className="ws-body vocab-size-note">{t('vocab.ai.fullHint')}</p>}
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
                if (jobId || importer.isError) clearDraft();
              }}
            />
          </>
        )}
        <p className="ws-body">{t(modes[mode].hint)}</p>
        {job && job.status !== 'complete' && (
          <div className="vocab-stats" role="status">
            <strong>{t('vocab.ai.progress', { percent: job.percent })}</strong>
            <span>{t(`vocab.ai.stage.${job.stage}`)}</span>
            <span>{t('vocab.ai.progressDetail', {
              candidates: job.candidate_count, generated: job.generated_count,
              batch: job.batch, total: job.batch_total, retries: job.retries,
            })}</span>
            <meter aria-hidden="true" min={0} max={100} value={job.percent} />
          </div>
        )}
        {job?.status === 'paused' && <p className="ws-body vocab-size-note">{t('vocab.ai.paused')}</p>}
        {draft && (
          <section className="vocab-draft">
            <header>
              <h3>{draft.label}</h3>
              <span className="ws-body">{draft.model}</span>
            </header>
            <div className="vocab-stats" role="status">
              <strong>{t('vocab.ai.generated', { count: draft.generated_count })}</strong>
              {usesGraph && draft.candidate_count > 0 && (
                <>
                  <span>{t('vocab.ai.coverage', {
                    percent: Math.round(1000 * draft.matched_count / draft.candidate_count) / 10,
                    matched: draft.matched_count, total: draft.candidate_count,
                  })}</span>
                  <meter aria-hidden="true" min={0} max={draft.candidate_count} value={draft.matched_count} />
                </>
              )}
              {(draft.fallback_count ?? 0) > 0 && (
                <span className="vocab-size-note">{t('vocab.ai.fallback', { count: draft.fallback_count ?? 0 })}</span>
              )}
              {target && draft.generated_count < target.min && (
                <span className="vocab-size-note">{t('vocab.ai.belowTarget', { min: target.min })}</span>
              )}
              {!target && draft.processed_count < draft.candidate_count && (
                <span className="vocab-size-note">
                  {t('vocab.ai.unprocessed', { count: draft.candidate_count - draft.processed_count })}
                </span>
              )}
            </div>
            {usesGraph && <p className="ws-body">{t('vocab.ai.sources')}</p>}
            <ConceptPreview concepts={draft.concepts} showSources={usesGraph} />
          </section>
        )}
        {failure && (
          <p role="alert">{t(errorMessages.get(failure) ?? 'vocab.ai.failed')}</p>
        )}
        {(graphChanged || importer.isError) && (
          <p role="alert">{t(graphChanged ? 'vocab.ai.changed' : 'vocab.ai.importFailed')}</p>
        )}
        <footer aria-live="polite">
          {(job?.status === 'paused' || (job?.status === 'failed' && job.generated_count > 0)) && jobId && (
            <button type="button" className="ws-btn ws-btn--primary" disabled={busy} onClick={() => resumeJob.mutate(jobId)}>
              {t('vocab.ai.resume')}
            </button>
          )}
          <button type="button" className={`ws-btn ${draft ? 'ws-btn--ghost' : 'ws-btn--primary'}`}
            disabled={busy || !canGenerate} onClick={generate}>
            {running && <Loader2 className="ws-spin" size={14} />}
            {t(running ? 'vocab.ai.generating' : draft ? 'vocab.ai.regenerate' : 'vocab.ai.generate')}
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
