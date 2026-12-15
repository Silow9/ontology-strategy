/**
 * src/workspaces/VocabularyWorkspace/VocabularyWorkspace.tsx
 *
 * Main Vocabulary workspace — composes the Sidebar (scheme list + tree + import)
 * and the PropertyPanel (concept details) into a responsive two-column layout.
 *
 * All data fetching is handled by TanStack Query hooks in `queries.ts`.
 */
import { useState } from 'react';
import { Sidebar } from './Sidebar';
import { PropertyPanel } from './PropertyPanel';
import type { ConceptNode } from './types';

const THEME_CSS = `
  .vocab-workspace {
    display: flex;
    width: 100%;
    height: 100%;
    background: var(--ws-nested-bg);
    overflow: hidden;
  }
  .vocab-main {
    flex: 1;
    display: flex;
    flex-direction: column;
    position: relative;
    overflow: hidden;
  }
  .vocab-main-content {
    flex: 1;
    overflow-y: auto;
  }
  .vocab-detail-glass {
    background: linear-gradient(135deg, rgba(13,17,23,0.75), rgba(22,27,34,0.6));
    backdrop-filter: blur(16px) saturate(1.2);
    -webkit-backdrop-filter: blur(16px) saturate(1.2);
    border: 1px solid rgba(88,166,255,0.15);
    box-shadow: 0 8px 32px rgba(0,0,0,0.5), inset 1px 1px 0 rgba(255,255,255,0.04);
    border-radius: 14px;
    height: 100%;
  }
  .vocab-generator {
    margin: auto;
    width: min(620px, 94vw);
    max-height: 90dvh;
    padding: 22px;
    color: var(--ws-text);
    background: var(--ws-facet);
    border: 1px solid var(--ws-border-strong);
    border-radius: var(--ws-radius-lg);
    overflow-wrap: anywhere;
  }
  .vocab-generator::backdrop { background: rgba(0,0,0,0.72); }
  .vocab-generator header, .vocab-generator h2, .vocab-generator footer {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .vocab-generator header { justify-content: space-between; margin-bottom: 16px; }
  .vocab-generator h2 { font-size: 18px; }
  .vocab-generator h2 svg { color: #7fd0ff; }
  .vocab-modes {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    border: none;
    min-width: 0;
    margin-bottom: 14px;
  }
  .vocab-modes label {
    flex: 1 0 auto;
    position: relative;
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 7px;
    padding: 10px;
    font-size: 13px;
    color: var(--text-muted);
    border: 1px solid var(--ws-border);
    border-radius: var(--ws-radius-sm);
    cursor: pointer;
  }
  .vocab-modes input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .vocab-modes label:has(:focus-visible) { outline: 2px solid #7fd0ff; }
  .vocab-modes label:has(:checked) {
    color: #9ee8d7;
    border-color: rgba(86,211,160,0.45);
    background: var(--ws-green-soft);
  }
  .vocab-modes:disabled label { cursor: default; opacity: 0.7; }
  .vocab-sizes label { flex: 1 0 108px; flex-direction: column; padding: 8px 4px; gap: 3px; }
  .vocab-sizes small { font-size: 12px; font-variant-numeric: tabular-nums; opacity: 0.88; }
  .vocab-generator .vocab-size-note { color: #efbf77; }
  .vocab-generator p.vocab-size-note { margin: 0 0 12px; }
  .vocab-stats {
    display: grid;
    gap: 6px;
    margin-bottom: 12px;
    font-size: 13px;
    font-variant-numeric: tabular-nums;
  }
  .vocab-stats meter { width: 100%; height: 8px; }
  .vocab-stats meter::-webkit-meter-bar { background: var(--ws-border); border: 0; }
  .vocab-stats meter::-webkit-meter-optimum-value { background: #56d3a0; }
  .vocab-active-graph { font-size: 13px; color: #9ee8d7; margin-bottom: 14px; }
  .vocab-generator textarea { resize: vertical; line-height: 1.6; margin-bottom: 6px; }
  .vocab-generator [role="alert"] { margin-top: 12px; font-size: 13px; color: var(--ws-red); }
  .vocab-generator footer { justify-content: flex-end; margin-top: 18px; flex-wrap: wrap; }
  .vocab-generator a { text-decoration: none; }
  .vocab-draft {
    margin-top: 16px;
    padding: 16px;
    border: 1px solid var(--ws-border);
    border-radius: var(--ws-radius);
    max-height: 40dvh;
    overflow-y: auto;
    background: var(--ws-surface);
  }
  .vocab-draft h3 { font-size: 16px; color: #9ee8d7; }
  .vocab-draft-tree { list-style: none; font-size: 13px; }
  .vocab-draft-tree ul { border-left: 1px solid var(--ws-border-strong); padding-left: 16px; }
  .vocab-draft-tree li { margin-top: 12px; }
  .vocab-draft-tree .ws-pill { margin-left: 8px; padding: 2px 7px; font-size: 11px; }
  .vocab-draft-tree p { line-height: 1.6; margin-top: 3px; color: var(--text-muted); }
`;

export function VocabularyWorkspace() {
  const [selectedConcept, setSelectedConcept] = useState<ConceptNode | null>(null);
  const [schemeUri, setSchemeUri] = useState<string | undefined>();

  return (
    <div className="vocab-workspace">
      <style>{THEME_CSS}</style>

      {/* Left: Sidebar with scheme list + concept tree + import */}
      <Sidebar onSelectConcept={setSelectedConcept} onActiveScheme={setSchemeUri} />

      {/* Right: Concept detail panel */}
      <div className="vocab-main">
        {/* Decorative background gradient */}
        <div style={{
          position: 'absolute', inset: 0, pointerEvents: 'none',
          background: 'radial-gradient(ellipse at top right, rgba(210,168,255,0.04), transparent 60%)',
        }} />

        <div className="vocab-main-content" style={{ padding: 32 }}>
          <div className="vocab-detail-glass">
            <PropertyPanel
              concept={selectedConcept}
              schemeUri={schemeUri}
              onSelectConcept={setSelectedConcept}
            />
          </div>
        </div>
      </div>
    </div>
  );
}