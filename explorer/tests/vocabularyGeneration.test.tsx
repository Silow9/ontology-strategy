import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';
import React from 'react';

const { window } = new JSDOM('<!doctype html><body></body>', { url: 'http://localhost' });
Object.assign(globalThis, {
  window, document: window.document, React, HTMLElement: window.HTMLElement, Node: window.Node,
});
Object.defineProperty(globalThis, 'navigator', { configurable: true, value: window.navigator });
window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
window.HTMLDialogElement.prototype.close = function () {
  this.open = false;
  this.dispatchEvent(new window.Event('close'));
};

const { fireEvent, render, cleanup, waitFor } = await import('@testing-library/react');
const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
const { setLocale } = await import('../src/i18n/index.ts');
const { VocabularyWorkspace } = await import('../src/workspaces/VocabularyWorkspace/VocabularyWorkspace.tsx');
setLocale('zh');

const originalFetch = globalThis.fetch;
test.afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
  globalThis.fetch = originalFetch;
});

function runningJob(id = 'job-1') {
  return {
    job_id: id, status: 'running', stage: 'select', percent: 0, candidate_count: 0, generated_count: 0,
    batch: 0, batch_total: 0, retries: 0, fallback_count: 0, error: null, draft: null,
  };
}

function completedJob(draft, id = 'job-1') {
  return {
    ...runningJob(id), status: 'complete', stage: 'complete', percent: 100,
    candidate_count: draft.candidate_count ?? 0, generated_count: draft.generated_count ?? 0,
    fallback_count: draft.fallback_count ?? 0, draft,
  };
}

async function shown(text: string) {
  const deadline = Date.now() + 1000;
  while (!document.body.textContent?.includes(text)) {
    if (Date.now() > deadline) throw new Error(`missing ${text}`);
    await new Promise(resolve => setTimeout(resolve, 20));
  }
}

function openGenerator() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { gcTime: Infinity } },
  });
  const view = render(<QueryClientProvider client={client}><VocabularyWorkspace /></QueryClientProvider>);
  fireEvent.click(view.getByRole('button', { name: 'AI 生成词表' }));
  return view;
}

function generateFromText() {
  const view = openGenerator();
  fireEvent.click(view.getByRole('radio', { name: '仅文本描述' }));
  const input = view.getByLabelText('主题或业务描述');
  assert.equal(view.getByRole('button', { name: '生成草稿' }).hasAttribute('disabled'), true);
  fireEvent.change(input, { target: { value: ' 设备 ' } });
  fireEvent.click(view.getByRole('button', { name: '生成草稿' }));
  return view;
}

test('the preview is read-only until confirmed, then selects the newly imported scheme', async () => {
  const schemes = [{ uri: 'urn:old', label: '旧词表' }];
  const imports: File[] = [];
  const requests: string[] = [];
  globalThis.fetch = async (url, init) => {
    requests.push(String(url));
    if (url === '/api/vocabulary/schemes') return Response.json(schemes);
    if (url === '/api/vocabulary/generate') {
      assert.deepEqual(JSON.parse(String(init?.body)), { mode: 'text', size: 'standard', locale: 'zh', topic: '设备' });
      return Response.json(runningJob());
    }
    if (url === '/api/vocabulary/jobs/job-1') {
      return Response.json(completedJob({
        label: '生产设备', scheme_uri: 'urn:new', model: 'example', turtle: 'draft content',
        generated_count: 2, matched_count: 0, candidate_count: 0, processed_count: 0, graph_id: null,
        concepts: [{ label: '机床', definition: '加工工件的设备', source: 'ai', children: [
          { label: '车床', definition: '用于车削的机床', source: 'ai', children: [] },
        ] }],
      }));
    }
    if (url === '/api/vocabulary/import') {
      imports.push((init?.body as FormData).get('file') as File);
      schemes.push({ uri: 'urn:new', label: '生产设备' });
      return Response.json({ status: 'success', nodes_added: 3, edges_added: 4 });
    }
    return Response.json([]);
  };
  const view = generateFromText();
  assert.ok(await view.findByText('用于车削的机床'));
  assert.ok(view.getByText('共生成 2 个词条（含子级）'));
  assert.ok(view.getByText(/未达到目标下限 30 个/));
  assert.equal(view.queryByText(/候选覆盖率/), null);
  assert.equal(imports.length, 0);
  fireEvent.click(view.getByRole('button', { name: '导入当前图谱' }));
  assert.ok(await view.findByText('已导入「生产设备」'));
  assert.equal(imports.length, 1);
  assert.equal(await imports[0].text(), 'draft content');
  await waitFor(() => assert.equal((view.getByRole('combobox') as HTMLSelectElement).value, 'urn:new'));
  assert.ok(requests.includes('/api/vocabulary/hierarchy?scheme=urn%3Anew'));
});

test('missing model settings show localized guidance and no import action', async () => {
  globalThis.fetch = async url => url === '/api/vocabulary/generate'
    ? Response.json({ detail: 'llm_not_configured' }, { status: 409 })
    : Response.json([]);
  const view = generateFromText();
  assert.match((await view.findByRole('alert')).textContent ?? '', /请先在「模型」页配置/);
  assert.equal(view.queryByText('导入当前图谱'), null);
});

test('graph + text is the default; mode changes discard previews and graph-only excludes typed text', async () => {
  const requests: unknown[] = [];
  let importedGraph: FormDataEntryValue | null = null;
  globalThis.fetch = async (url, init) => {
    if (url === '/api/graphs') return Response.json({ active_id: 'g1', graphs: [
      { id: 'g2', name: '其他' }, { id: 'g1', name: '注塑流程' },
    ] });
    if (url === '/api/vocabulary/generate') {
      const body = JSON.parse(String(init?.body));
      requests.push(body);
      return Response.json(runningJob());
    }
    if (url === '/api/vocabulary/jobs/job-1') {
      const body = requests.at(-1) as { mode: string };
      return Response.json(completedJob({
        graph_id: 'g1', label: '生产', scheme_uri: 'urn:new', model: 'example', turtle: 'draft',
        generated_count: body.mode === 'graph' ? 1 : 2, matched_count: 1, candidate_count: 8, processed_count: 8,
        concepts: [{ label: '设备', source: 'graph', definition: '生产设备', children: body.mode === 'graph' ? [] : [
          { label: '注塑机', source: 'ai', definition: '用于注塑的设备', children: [] },
        ] }],
      }));
    }
    if (url === '/api/vocabulary/import') {
      importedGraph = (init?.body as FormData).get('graph_id');
      return Response.json({ status: 'success' });
    }
    return Response.json([]);
  };
  const view = openGenerator();
  assert.ok((view.getByRole('radio', { name: '图谱 + 文本' }) as HTMLInputElement).checked);
  await view.findByText('当前图谱：注塑流程');
  const generate = () => fireEvent.click(view.getByRole('button', { name: '生成草稿' }));
  generate();
  assert.ok(await view.findByText('AI 补充'));
  assert.ok(view.getByText('图谱候选覆盖率 12.5% · 匹配 1 / 8 个候选术语'));
  assert.ok(view.getByText('来自图谱'));
  fireEvent.change(view.getByLabelText('补充要求（可选）'), { target: { value: '聚焦设备' } });
  assert.equal(view.queryByText('导入当前图谱'), null);
  generate();
  await view.findByText('AI 补充');
  fireEvent.click(view.getByRole('radio', { name: '仅当前图谱' }));
  assert.equal(view.queryByRole('textbox'), null);
  assert.equal(view.queryByText('导入当前图谱'), null);
  generate();
  await shown('来自图谱');
  assert.ok(view.getByText('来自图谱'));
  assert.equal(view.queryByText('AI 补充'), null);
  assert.deepEqual(requests, [
    { mode: 'hybrid', size: 'standard', locale: 'zh', graph_id: 'g1', topic: '' },
    { mode: 'hybrid', size: 'standard', locale: 'zh', graph_id: 'g1', topic: '聚焦设备' },
    { mode: 'graph', size: 'standard', locale: 'zh', graph_id: 'g1' },
  ]);
  fireEvent.click(view.getByRole('button', { name: '导入当前图谱' }));
  await view.findByText('已导入「生产」');
  assert.equal(importedGraph, 'g1');
});

test('a running job shows batch progress without discarding earlier batches', async () => {
  globalThis.fetch = async url => {
    if (url === '/api/graphs') return Response.json({ active_id: 'g1', graphs: [{ id: 'g1', name: '设备图' }] });
    if (url === '/api/vocabulary/generate') return Response.json(runningJob());
    if (url === '/api/vocabulary/jobs/job-1') {
      return Response.json({
        ...runningJob(), stage: 'define', percent: 62, candidate_count: 159,
        generated_count: 98, batch: 7, batch_total: 11, retries: 3,
      });
    }
    return Response.json([]);
  };
  const view = openGenerator();
  await view.findByText('当前图谱：设备图');
  fireEvent.click(view.getByRole('button', { name: '生成草稿' }));
  assert.ok(await view.findByText(/正在生成词表… 62%/));
  assert.match(view.getByText(/候选术语 159 个/).textContent ?? '', /第 7 \/ 11 批/);
  assert.ok(view.getByText(/待重试 3 个/));
  assert.ok(view.getByText('正在生成术语定义'));
  assert.ok(view.getByRole('button', { name: '正在生成…' }).hasAttribute('disabled'));
});

test('size selection resets the draft and full coverage is scoped to graph modes', async () => {
  const sizes: string[] = [];
  globalThis.fetch = async (url, init) => {
    if (url === '/api/graphs') return Response.json({ active_id: 'g1', graphs: [{ id: 'g1', name: '设备图' }] });
    if (url === '/api/vocabulary/generate') {
      sizes.push(JSON.parse(String(init?.body)).size);
      return Response.json(runningJob());
    }
    if (url === '/api/vocabulary/jobs/job-1') {
      return Response.json(completedJob({
        graph_id: 'g1', label: '设备', model: 'example', scheme_uri: 'urn:one', turtle: 'draft',
        generated_count: 1, matched_count: 1, candidate_count: 810, processed_count: 800,
        concepts: [{ label: '设备', definition: '生产设备', children: [], source: 'graph' }],
      }));
    }
    return Response.json([]);
  };
  const view = openGenerator();
  await view.findByText('当前图谱：设备图');
  for (const name of [/精简/, /详细/, /全量/]) {
    fireEvent.click(view.getByRole('radio', { name }));
    assert.equal(view.queryByText('导入当前图谱'), null);
    fireEvent.click(view.getByRole('button', { name: '生成草稿' }));
    await view.findByText('导入当前图谱');
  }
  assert.deepEqual(sizes, ['compact', 'detailed', 'full']);
  assert.ok(view.getByText(/还有 10 个候选术语未处理/));
  fireEvent.click(view.getByRole('radio', { name: '仅文本描述' }));
  assert.equal(view.queryByRole('radio', { name: /全量/ }), null);
  assert.ok((view.getByRole('radio', { name: /标准/ }) as HTMLInputElement).checked);
});

test('a switch during review refreshes the graph name and blocks a stale draft', async () => {
  let active = 'first';
  globalThis.fetch = async url => {
    if (url === '/api/graphs') {
      return Response.json({ active_id: active, graphs: [{ id: active, name: active }] });
    }
    if (url === '/api/vocabulary/generate') return Response.json(runningJob());
    if (url === '/api/vocabulary/jobs/job-1') {
      return Response.json(completedJob({
        graph_id: 'first', label: '设备', model: 'example', scheme_uri: 'urn:one', turtle: 'draft',
        generated_count: 1, matched_count: 1, candidate_count: 1, processed_count: 1,
        concepts: [{ label: '设备', definition: '生产设备', children: [], source: 'graph' }],
      }));
    }
    if (url === '/api/vocabulary/import') {
      active = 'second';
      return Response.json({ detail: 'graph_changed' }, { status: 409 });
    }
    return Response.json([]);
  };
  const view = openGenerator();
  await view.findByText('当前图谱：first');
  fireEvent.click(view.getByRole('button', { name: '生成草稿' }));
  const confirm = await view.findByRole('button', { name: '导入当前图谱' });
  fireEvent.click(confirm);
  await view.findByText('当前图谱：second');
  assert.match(view.getByRole('alert').textContent ?? '', /已切换/);
  assert.ok(confirm.hasAttribute('disabled'));
  assert.ok(view.getByRole('button', { name: '重新生成' }));
});
