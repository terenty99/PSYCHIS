function plain(value) {
  return JSON.parse(JSON.stringify(value, (_key, item) => {
    if (typeof item === "function" || typeof item === "undefined") return undefined;
    if (typeof item === "number" && !Number.isFinite(item)) throw new Error("NonFiniteGraphValue");
    return item;
  }));
}

export function snapshotGraph(nodes, edges) {
  const stableNodes = nodes.filter((node) => !["generating_preview", "generating_preview_branch"].includes(node.type) && !node.data?.isGenerating);
  const stableIds = new Set(stableNodes.map((node) => node.id));
  const previewIds = new Set(nodes.filter((node) => !stableIds.has(node.id)).map((node) => node.id));
  const stableEdges = edges.filter((edge) => !edge.data?.isConstructing && !previewIds.has(edge.source) && !previewIds.has(edge.target));
  return plain({ nodes: stableNodes.map(({ id, type, position, data }) => ({ id, type, position, data })), edges: stableEdges });
}

export function graphDelta(before, after) {
  const compare = (previous, current) => {
    const oldMap = new Map(previous.map((item) => [item.id, item]));
    const newMap = new Map(current.map((item) => [item.id, item]));
    return {
      added: current.filter((item) => !oldMap.has(item.id)),
      updated: current.filter((item) => oldMap.has(item.id) && JSON.stringify(oldMap.get(item.id)) !== JSON.stringify(item)),
      removed: previous.filter((item) => !newMap.has(item.id)).map((item) => item.id),
    };
  };
  return { nodes: compare(before.nodes, after.nodes), edges: compare(before.edges, after.edges) };
}

export function validateGraph(graph) {
  const nodeIds = graph.nodes.map((node) => node.id);
  const edgeIds = graph.edges.map((edge) => edge.id);
  if ([...nodeIds, ...edgeIds].some((id) => typeof id !== "string" || !id)) return false;
  if (new Set(nodeIds).size !== nodeIds.length || new Set(edgeIds).size !== edgeIds.length) return false;
  const existing = new Set(nodeIds);
  return graph.edges.every((edge) => existing.has(edge.source) && existing.has(edge.target));
}
