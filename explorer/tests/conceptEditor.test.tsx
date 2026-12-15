import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';
import React, { useState } from 'react';

const { window } = new JSDOM('<!doctype html><body></body>', { url: 'http://localhost' });
Object.assign(globalThis, {
  window, document: window.document, React, HTMLElement: window.HTMLElement, Node: window.Node,
});
Object.defineProperty(globalThis, 'navigator', { configurable: true, value: window.navigator });

const { fireEvent, render, cleanup, waitFor } = await import('@testing-library/react');
const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
const { setLocale } = await import('../src/i18n/index.ts');
const { PropertyPanel } = await import('../src/workspaces/VocabularyWorkspace/PropertyPanel.tsx');
setLocale('zh');

const originalFetch = globalThis.fetch;
test.afterEach(() => {
  cleanup();
  globalThis.fetch = originalFetch;
});

const concept = {
  uri: 'urn:a',
  pref_label: '设备',
  alt_labels: ['机器'],
  description: '成型设备',
  notation: 'EQ',
  scheme_uri: 'urn:s',
  parent_uri: null,
  children: [{
    uri: 'urn:b', pref_label: '注塑机', alt_labels: [], scheme_uri: 'urn:s', parent_uri: 'urn:a',
  }],
};

const hierarchy = [
  concept,
  {
    uri: 'urn:c', pref_label: '材料', alt_labels: [], scheme_uri: 'urn:s', parent_uri: null, children: null,
  },
];

function renderPanel() {
  const requests: { url: string; method: string; body: unknown }[] = [];
  globalThis.fetch = async (url, init) => {
    const target = String(url);
    const method = init?.method || 'GET';
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    requests.push({ url: target, method, body });
    if (target.startsWith('/api/vocabulary/hierarchy')) return Response.json(hierarchy);
    if (target === '/api/vocabulary/concepts' && method === 'PATCH') {
      return Response.json({ ...body, children: undefined });
    }
    if (target === '/api/vocabulary/concepts' && method === 'POST') {
      return Response.json({ ...body, uri: 'urn:new' });
    }
    if (target.startsWith('/api/vocabulary/concepts') && method === 'DELETE') {
      return new Response(null, { status: 204 });
    }
    return new Response('missing', { status: 404 });
  };
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function Harness() {
    const [current, setCurrent] = useState(concept);
    return (
      <QueryClientProvider client={client}>
        <PropertyPanel concept={current} schemeUri="urn:s" onSelectConcept={setCurrent} />
      </QueryClientProvider>
    );
  }
  return { view: render(<Harness />), requests };
}

test('the selected concept can be renamed and keeps its narrower concepts', async () => {
  const { view, requests } = renderPanel();
  assert.equal(view.getByRole('heading', { name: '设备' }).textContent, '设备');
  fireEvent.click(view.getByRole('button', { name: '编辑' }));
  fireEvent.change(view.getByLabelText('首选标签'), { target: { value: '装备' } });
  await waitFor(() => {
    const parent = view.getByLabelText('上位概念') as HTMLSelectElement;
    assert.ok([...parent.options].some((option) => option.value === 'urn:c'));
    assert.equal([...parent.options].some((option) => option.value === 'urn:b'), false);
  });
  fireEvent.click(view.getByRole('button', { name: '保存' }));
  await waitFor(() => assert.equal(view.getByRole('heading', { name: '装备' }).textContent, '装备'));
  const saved = requests.find((request) => request.method === 'PATCH');
  assert.equal(saved?.body.pref_label, '装备');
  assert.deepEqual(saved?.body.alt_labels, ['机器']);
  assert.equal(saved?.body.parent_uri, null);
  assert.equal(view.getByText('注塑机').textContent, '注塑机');
});

test('a narrower concept is created under the selected concept and a concept can be deleted', async () => {
  const { view, requests } = renderPanel();
  fireEvent.click(view.getByRole('button', { name: '添加下位概念' }));
  fireEvent.change(view.getByLabelText('首选标签'), { target: { value: '模具' } });
  fireEvent.click(view.getByRole('button', { name: '添加概念' }));
  await waitFor(() => assert.equal(view.getByRole('heading', { name: '模具' }).textContent, '模具'));
  const created = requests.find((request) => request.method === 'POST');
  assert.equal(created?.body.parent_uri, 'urn:a');
  assert.equal(created?.body.pref_label, '模具');

  fireEvent.click(view.getByRole('button', { name: '删除' }));
  assert.match(view.getByText(/下位概念会挂到原来的上位概念下/).textContent || '', /删除这个概念/);
  fireEvent.click(view.getByRole('button', { name: '删除' }));
  await waitFor(() => assert.equal(view.getByText('未选择概念').textContent, '未选择概念'));
  assert.equal(requests.some((request) => request.method === 'DELETE' && request.url.includes('uri=urn%3Anew')), true);
});
