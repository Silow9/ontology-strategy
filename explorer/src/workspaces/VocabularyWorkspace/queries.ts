// queries.ts
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { GRAPH_LIBRARY_QUERY_KEY } from '../GraphWorkspace/graphLibrary';
import type { VocabularyScheme, ConceptNode, ImportResponse } from './types';

export type GenerationMode = 'graph' | 'text' | 'hybrid';

interface GenerationRequest {
  mode: GenerationMode;
  topic?: string;
  graph_id?: string;
}

export interface DraftConcept {
  label: string;
  definition: string;
  source: 'graph' | 'ai';
  children: DraftConcept[];
}

export interface VocabularyDraft {
  label: string;
  graph_id: string | null;
  concepts: DraftConcept[];
  scheme_uri: string;
  turtle: string;
  model: string;
}

export function useGenerateVocabulary() {
  return useMutation({
    mutationFn: async (request: GenerationRequest): Promise<VocabularyDraft> => {
      const response = await fetch('/api/vocabulary/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      return data;
    },
  });
}

const fetchSchemes = async (): Promise<VocabularyScheme[]> => {
  const res = await fetch('/api/vocabulary/schemes');
  if (!res.ok) throw new Error('Failed to fetch vocabularies');
  return res.json();
};

const fetchHierarchy = async (schemeUri: string): Promise<ConceptNode[]> => {
  const res = await fetch(`/api/vocabulary/hierarchy?scheme=${encodeURIComponent(schemeUri)}`);
  if (!res.ok) throw new Error('Failed to fetch hierarchy');
  return res.json();
};

// Updated to return the ImportResponse
const importVocabulary = async (file: File, graphId?: string | null): Promise<ImportResponse> => {
  const formData = new FormData();
  formData.append('file', file);
  if (graphId) formData.append('graph_id', graphId);
  const res = await fetch('/api/vocabulary/import', {
    method: 'POST',
    body: formData,
  });
  if (res.status === 409) throw new Error('graph_changed');
  if (!res.ok) throw new Error('Failed to import vocabulary');
  return res.json(); 
};

export const useVocabularies = () => {
  return useQuery({ 
    queryKey: ['vocabularies'], 
    queryFn: fetchSchemes 
  });
};

export const useConceptHierarchy = (schemeUri: string | undefined) => {
  return useQuery({
    queryKey: ['hierarchy', schemeUri],
    queryFn: () => fetchHierarchy(schemeUri!),
    enabled: !!schemeUri, 
  });
};

export const useImportVocabulary = (graphId?: string | null) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => importVocabulary(file, graphId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vocabularies'] });
      queryClient.invalidateQueries({ queryKey: GRAPH_LIBRARY_QUERY_KEY });
    },
  });
};