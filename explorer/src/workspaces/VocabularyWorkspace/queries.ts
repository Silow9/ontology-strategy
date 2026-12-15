// queries.ts
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { GRAPH_LIBRARY_QUERY_KEY } from '../GraphWorkspace/graphLibrary';
import type { VocabularyScheme, ConceptNode, ImportResponse } from './types';

export type GenerationMode = 'graph' | 'text' | 'hybrid';
export type GenerationSize = 'compact' | 'standard' | 'detailed' | 'full';

interface GenerationRequest {
  mode: GenerationMode;
  size: GenerationSize;
  locale: 'en' | 'zh';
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
  candidate_count: number;
  processed_count: number;
  matched_count: number;
  generated_count: number;
  fallback_count?: number;
  concepts: DraftConcept[];
  scheme_uri: string;
  turtle: string;
  model: string;
}

export interface VocabularyJob {
  job_id: string;
  status: 'running' | 'complete' | 'failed' | 'paused';
  stage: 'select' | 'translate' | 'classify' | 'define' | 'add' | 'assemble' | 'complete';
  percent: number;
  candidate_count: number;
  generated_count: number;
  batch: number;
  batch_total: number;
  retries: number;
  fallback_count: number;
  error: string | null;
  draft: VocabularyDraft | null;
}

export const VOCABULARY_JOB_STORAGE_KEY = 'semantica.vocabulary-job';

export function useVocabularyJob(jobId: string | null) {
  return useQuery({
    queryKey: ['vocabulary-job', jobId],
    queryFn: async (): Promise<VocabularyJob> => {
      const response = await fetch(`/api/vocabulary/jobs/${jobId}`);
      const data = await response.json();
      if (response.status === 404) {
        window.sessionStorage.removeItem(VOCABULARY_JOB_STORAGE_KEY);
        throw new Error('vocabulary_job_not_found');
      }
      if (!response.ok) throw new Error(data.detail);
      return data;
    },
    enabled: !!jobId,
    refetchInterval: query => query.state.data?.status === 'running' ? 800 : false,
  });
}

export function useGenerateVocabulary() {
  return useMutation({
    mutationFn: async (request: GenerationRequest): Promise<VocabularyJob> => {
      const response = await fetch('/api/vocabulary/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      window.sessionStorage.setItem(VOCABULARY_JOB_STORAGE_KEY, data.job_id);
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

export function useResumeVocabularyJob() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (jobId: string): Promise<VocabularyJob> => {
      const response = await fetch(`/api/vocabulary/jobs/${jobId}/resume`, { method: 'POST' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      return data;
    },
    onSuccess: job => {
      queryClient.setQueryData(['vocabulary-job', job.job_id], job);
    },
  });
}

export interface ConceptWrite {
  scheme_uri: string;
  pref_label: string;
  alt_labels: string[];
  description: string;
  notation: string;
  parent_uri: string | null;
}

export interface ConceptUpdate extends ConceptWrite {
  uri: string;
}

async function conceptError(response: Response, fallback: string): Promise<never> {
  const data = await response.json().catch(() => ({}));
  throw new Error(typeof data.detail === 'string' ? data.detail : fallback);
}

export function useUpdateConcept(schemeUri?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: ConceptUpdate): Promise<ConceptNode> => {
      const response = await fetch('/api/vocabulary/concepts', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) await conceptError(response, 'save_failed');
      return response.json();
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hierarchy', schemeUri] });
      queryClient.invalidateQueries({ queryKey: ['vocabularies'] });
    },
  });
}

export function useCreateConcept(schemeUri?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: ConceptWrite): Promise<ConceptNode> => {
      const response = await fetch('/api/vocabulary/concepts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) await conceptError(response, 'create_failed');
      return response.json();
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hierarchy', schemeUri] });
      queryClient.invalidateQueries({ queryKey: ['vocabularies'] });
    },
  });
}

export function useDeleteConcept(schemeUri?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (uri: string) => {
      const params = new URLSearchParams({ uri, scheme: schemeUri || '' });
      const response = await fetch(`/api/vocabulary/concepts?${params}`, { method: 'DELETE' });
      if (!response.ok) await conceptError(response, 'delete_failed');
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['hierarchy', schemeUri] });
      queryClient.invalidateQueries({ queryKey: ['vocabularies'] });
    },
  });
}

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