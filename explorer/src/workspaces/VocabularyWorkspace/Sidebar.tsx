/**
 * src/workspaces/VocabularyWorkspace/Sidebar.tsx
 *
 * Left sidebar for the Vocabulary workspace.
 * - Lists available SKOS ConceptSchemes
 * - Shows the concept hierarchy tree for the active scheme
 * - Includes the import dropzone
 */
import { useEffect, useState } from 'react';
import { useVocabularies, useConceptHierarchy } from './queries';
import { ConceptTree } from './ConceptTree';
import { ImportDropzone } from './ImportDropzone';
import { VocabularyGenerator } from './VocabularyGenerator';
import type { ConceptNode, VocabularyScheme } from './types';
import { useI18n } from '../../i18n';

interface SidebarProps {
  onSelectConcept: (concept: ConceptNode | null) => void;
  onActiveScheme?: (uri: string | undefined) => void;
}

export function Sidebar({ onSelectConcept, onActiveScheme }: SidebarProps) {
  const { t } = useI18n();
  const { data: schemes = [], isLoading: schemesLoading } = useVocabularies();
  const [activeScheme, setActiveScheme] = useState<string | undefined>();

  // Auto-select first scheme
  const selectedSchemeUri = activeScheme ?? schemes[0]?.uri;

  function selectScheme(uri: string) {
    setActiveScheme(uri);
    onSelectConcept(null);
  }

  useEffect(() => {
    onActiveScheme?.(selectedSchemeUri);
  }, [onActiveScheme, selectedSchemeUri]);

  const {
    data: hierarchy = [],
    isLoading: treeLoading,
  } = useConceptHierarchy(selectedSchemeUri);

  return (
    <div style={{
      width: 340, display: 'flex', flexDirection: 'column',
      borderRight: '1px solid rgba(88,166,255,0.15)',
      background: 'var(--ws-nested-bg)', overflow: 'hidden',
    }}>
      {/* Header */}
      <div style={{
        padding: '20px 20px 16px',
        borderBottom: '1px solid rgba(88,166,255,0.15)',
      }}>
        <h2 style={{ fontSize: 18, color: '#c9d1d9', margin: '0 0 4px 0', fontWeight: 600 }}>
          {t("vocab.title")}
        </h2>
        <p style={{ color: '#8b949e', fontSize: 13, margin: 0 }}>
          {schemes.length
            ? t("summary.loaded", { count: schemes.length })
            : t("vocab.noneLoaded")}
        </p>
      </div>

      {/* Scheme selector */}
      <div style={{ padding: '12px 16px', borderBottom: '1px solid rgba(88,166,255,0.1)' }}>
        {schemesLoading ? (
          <div style={{ color: '#8b949e', fontSize: 13 }}>{t("summary.loading")}</div>
        ) : schemes.length === 0 ? (
          <div style={{ color: '#484f58', fontSize: 13, fontStyle: 'italic' }}>
            {t("vocab.empty")}
          </div>
        ) : (
          <select
            value={selectedSchemeUri || ''}
            onChange={(e) => selectScheme(e.target.value)}
            style={{
              width: '100%', appearance: 'none',
              background: 'rgba(0,0,0,0.3)',
              border: '1px solid rgba(88,166,255,0.2)',
              color: '#c9d1d9', padding: '8px 12px',
              borderRadius: 6, fontSize: 13, cursor: 'pointer',
              outline: 'none',
            }}
          >
            {schemes.map((s: VocabularyScheme) => (
              <option key={s.uri} value={s.uri} style={{ background: '#080808' }}>
                {s.label}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Concept Tree */}
      <div style={{
        flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column',
      }}>
        {treeLoading ? (
          <div style={{ padding: 20, color: '#8b949e', fontSize: 13, textAlign: 'center' }}>
            {t("vocab.hierarchy")}
          </div>
        ) : hierarchy.length === 0 ? (
          <div style={{ padding: 20, color: '#484f58', fontSize: 13, textAlign: 'center', fontStyle: 'italic' }}>
            {selectedSchemeUri
              ? t("summary.noConcepts")
              : t("vocab.selectScheme")}
          </div>
        ) : (
          <div style={{ flex: 1, overflow: 'hidden' }}>
            <ConceptTree data={hierarchy} onSelectConcept={onSelectConcept} />
          </div>
        )}
      </div>

      {/* Import area */}
      <div style={{
        padding: '12px 16px',
        borderTop: '1px solid rgba(88,166,255,0.15)',
      }}>
        <VocabularyGenerator onImported={selectScheme} />
        <ImportDropzone />
      </div>
    </div>
  );
}
