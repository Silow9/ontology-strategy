const VOCABULARY_NODE_TYPES = new Set([
  "skos:Concept",
  "skos:ConceptScheme",
  "http://www.w3.org/2004/02/skos/core#Concept",
  "http://www.w3.org/2004/02/skos/core#ConceptScheme",
]);

const STORAGE_KEY = "semantica.graph.show-vocabulary";

export function isVocabularyNodeType(type: unknown): boolean {
  return typeof type === "string" && VOCABULARY_NODE_TYPES.has(type);
}

export function readVocabularyLayerVisible(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function writeVocabularyLayerVisible(visible: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(visible));
  } catch {
    // The toggle still applies for this session when storage is unavailable.
  }
}
