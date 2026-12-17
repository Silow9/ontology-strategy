import assert from "node:assert/strict";
import test from "node:test";
import Graph from "graphology";

import type { NodeAttributes } from "../src/store/graphStore.ts";
import { syncGraphLayerVisibility } from "../src/workspaces/GraphWorkspace/graphLayerVisibility.ts";
import { resolveNodeElementStyle } from "../src/workspaces/GraphWorkspace/graphSceneState.ts";
import { GRAPH_THEME } from "../src/workspaces/GraphWorkspace/graphTheme.ts";

function node(nodeType: string, layerHidden?: boolean): NodeAttributes {
  return {
    label: nodeType,
    content: nodeType,
    x: 0,
    y: 0,
    size: 8,
    color: "#123456",
    nodeType,
    properties: {},
    layerHidden,
  };
}

test("turning a layer off hides those nodes and their edges, and back on shows them", () => {
  const graph = new Graph({ type: "directed", multi: true });
  graph.addNode("business", node("Person"));
  graph.addNode("term", node("skos:Concept"));
  graph.addNode("klass", node("owl:Class"));
  const businessTerm = graph.addEdge("business", "term", { edgeType: "related", weight: 1, properties: {} });
  const klassTerm = graph.addEdge("klass", "term", { edgeType: "seeAlso", weight: 1, properties: {} });

  assert.equal(syncGraphLayerVisibility(graph, false, true), true);
  assert.equal(graph.getNodeAttribute("term", "layerHidden"), true);
  assert.equal(Boolean(graph.getNodeAttribute("klass", "layerHidden")), false);
  assert.equal(Boolean(graph.getNodeAttribute("business", "layerHidden")), false);
  assert.equal(graph.getEdgeAttribute(businessTerm, "layerHidden"), true);
  assert.equal(graph.getEdgeAttribute(klassTerm, "layerHidden"), true);
  assert.equal(resolveNodeElementStyle(GRAPH_THEME, "inspection", "default", node("skos:Concept", true), "概念").hidden, true);
  assert.equal(resolveNodeElementStyle(GRAPH_THEME, "inspection", "default", node("Person"), "人").hidden, false);

  assert.equal(syncGraphLayerVisibility(graph, false, false), true);
  assert.equal(graph.getNodeAttribute("klass", "layerHidden"), true);

  assert.equal(syncGraphLayerVisibility(graph, true, true), true);
  assert.equal(graph.getNodeAttribute("term", "layerHidden"), false);
  assert.equal(graph.getNodeAttribute("klass", "layerHidden"), false);
  assert.equal(graph.getEdgeAttribute(businessTerm, "layerHidden"), false);
  assert.equal(syncGraphLayerVisibility(graph, true, true), false);
});
