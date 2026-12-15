const ONTOLOGY_NODE_TYPES = new Set([
  "owl:Ontology",
  "owl:Class",
  "rdfs:Class",
  "owl:Restriction",
  "owl:ObjectProperty",
  "owl:DatatypeProperty",
  "owl:AnnotationProperty",
  "owl:TransitiveProperty",
  "owl:SymmetricProperty",
  "owl:FunctionalProperty",
  "owl:InverseFunctionalProperty",
  "rdfs:Property",
  "rdf:Property",
  "http://www.w3.org/2002/07/owl#Ontology",
  "http://www.w3.org/2002/07/owl#Class",
  "http://www.w3.org/2000/01/rdf-schema#Class",
  "http://www.w3.org/2002/07/owl#Restriction",
  "http://www.w3.org/2002/07/owl#ObjectProperty",
  "http://www.w3.org/2002/07/owl#DatatypeProperty",
  "http://www.w3.org/2002/07/owl#AnnotationProperty",
  "http://www.w3.org/2002/07/owl#TransitiveProperty",
  "http://www.w3.org/2002/07/owl#SymmetricProperty",
  "http://www.w3.org/2002/07/owl#FunctionalProperty",
  "http://www.w3.org/2002/07/owl#InverseFunctionalProperty",
  "http://www.w3.org/1999/02/22-rdf-syntax-ns#Property",
]);

const STORAGE_KEY = "semantica.graph.show-ontology";

export function isOntologyNodeType(type: unknown): boolean {
  return typeof type === "string" && ONTOLOGY_NODE_TYPES.has(type);
}

export function readOntologyLayerVisible(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function writeOntologyLayerVisible(visible: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(visible));
  } catch {
    // The toggle still applies for this session when storage is unavailable.
  }
}
