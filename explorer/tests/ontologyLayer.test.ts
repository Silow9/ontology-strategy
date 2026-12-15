import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const { window } = new JSDOM('<!doctype html><body></body>', { url: 'http://localhost' });
Object.assign(globalThis, { window });

const {
  isOntologyNodeType,
  readOntologyLayerVisible,
  writeOntologyLayerVisible,
} = await import('../src/workspaces/GraphWorkspace/ontologyLayer.ts');

test('ontology classes and properties are hidden by the ontology layer; instances and vocabulary are not', () => {
  assert.equal(isOntologyNodeType('owl:Class'), true);
  assert.equal(isOntologyNodeType('owl:ObjectProperty'), true);
  assert.equal(isOntologyNodeType('http://www.w3.org/2002/07/owl#Ontology'), true);
  assert.equal(isOntologyNodeType('owl:NamedIndividual'), false);
  assert.equal(isOntologyNodeType('skos:Concept'), false);
  assert.equal(isOntologyNodeType('Equipment'), false);
});

test('the ontology layer stays off until the user turns it on', () => {
  window.localStorage.clear();
  assert.equal(readOntologyLayerVisible(), false);
  writeOntologyLayerVisible(true);
  assert.equal(readOntologyLayerVisible(), true);
});
