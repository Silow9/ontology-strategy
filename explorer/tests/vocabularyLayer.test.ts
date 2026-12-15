import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const { window } = new JSDOM('<!doctype html><body></body>', { url: 'http://localhost' });
Object.assign(globalThis, { window });

const {
  isVocabularyNodeType,
  readVocabularyLayerVisible,
  writeVocabularyLayerVisible,
} = await import('../src/workspaces/GraphWorkspace/vocabularyLayer.ts');

test('SKOS concepts and schemes count as the vocabulary layer, business nodes do not', () => {
  assert.equal(isVocabularyNodeType('skos:Concept'), true);
  assert.equal(isVocabularyNodeType('skos:ConceptScheme'), true);
  assert.equal(isVocabularyNodeType('http://www.w3.org/2004/02/skos/core#Concept'), true);
  assert.equal(isVocabularyNodeType('Equipment'), false);
  assert.equal(isVocabularyNodeType('owl:Class'), false);
  assert.equal(isVocabularyNodeType(undefined), false);
});

test('the vocabulary layer is hidden until the user turns it on, and the choice is remembered', () => {
  window.localStorage.clear();
  assert.equal(readVocabularyLayerVisible(), false);
  writeVocabularyLayerVisible(true);
  assert.equal(readVocabularyLayerVisible(), true);
  writeVocabularyLayerVisible(false);
  assert.equal(readVocabularyLayerVisible(), false);
});
