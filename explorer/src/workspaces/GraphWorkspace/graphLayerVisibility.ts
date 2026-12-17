import type Graph from "graphology";

import type { EdgeAttributes, NodeAttributes } from "../../store/graphStore";
import { isOntologyNodeType } from "./ontologyLayer";
import { isVocabularyNodeType } from "./vocabularyLayer";

/** Mark vocabulary and ontology nodes for the current layer switches. Returns whether any flag changed. */
export function syncGraphLayerVisibility(
  graph: Graph,
  showVocabulary: boolean,
  showOntology: boolean,
): boolean {
  let changed = false;
  graph.forEachNode((nodeId, attrs) => {
    const node = attrs as NodeAttributes;
    const layerHidden = (!showVocabulary && isVocabularyNodeType(node.nodeType))
      || (!showOntology && isOntologyNodeType(node.nodeType));
    if (Boolean(node.layerHidden) !== layerHidden) {
      graph.setNodeAttribute(nodeId, "layerHidden", layerHidden);
      changed = true;
    }
  });
  graph.forEachEdge((edgeId, attrs, source, target) => {
    const edge = attrs as EdgeAttributes;
    const layerHidden = Boolean(graph.getNodeAttribute(source, "layerHidden"))
      || Boolean(graph.getNodeAttribute(target, "layerHidden"));
    if (Boolean(edge.layerHidden) !== layerHidden) {
      graph.setEdgeAttribute(edgeId, "layerHidden", layerHidden);
      changed = true;
    }
  });
  return changed;
}
