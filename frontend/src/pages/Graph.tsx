import { useQuery } from "@tanstack/react-query";
import { Background, Controls, type Edge, Handle, MarkerType, type Node, type NodeProps, Position, ReactFlow, ReactFlowProvider, useReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Empty, Failure, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import type { GraphEdge, GraphNode } from "@/lib/types";

/* Seven kinds cannot be told apart by colour alone, so every node also carries a shape letter. */
const KIND: Record<string, { name: string; colour: string; letter: string }> = {
  technology: { name: "Technologies", colour: "#338ced", letter: "T" }, person: { name: "People", colour: "#e76624", letter: "P" }, organization: { name: "Organizations", colour: "#00a888", letter: "O" },
  concept: { name: "Concepts", colour: "#d28e05", letter: "C" }, project: { name: "Projects", colour: "#e24d8b", letter: "J" }, event: { name: "Events", colour: "#0aac23", letter: "E" }, date: { name: "Dates", colour: "#9887ef", letter: "D" },
};
type EntityNode = Node<{ entity: GraphNode; active: boolean; dim: boolean }, "entity">;

function EntityView({ data: { entity, active, dim } }: NodeProps<EntityNode>) {
  const k = KIND[entity.kind];
  return (
    <div className={`flex items-center gap-2 rounded-full border bg-panel py-1 pl-1 pr-3 transition-opacity ${active ? "border-ink" : "border-line"} ${dim ? "opacity-25" : ""}`} style={{ fontSize: 12 + Math.min(8, entity.documents * 1.5) }}>
      <span aria-hidden className="grid h-[1.6em] w-[1.6em] place-items-center rounded-full text-[.75em] font-bold text-night" style={{ background: k.colour }}>{k.letter}</span>{entity.name}
      <Handle type="target" position={Position.Top} className="!invisible !left-1/2 !top-1/2" /><Handle type="source" position={Position.Top} className="!invisible !left-1/2 !top-1/2" />
    </div>
  );
}
const nodeTypes = { entity: EntityView };

function layout(nodes: GraphNode[], edges: GraphEdge[]): Map<string, { x: number; y: number }> {
  const points = nodes.map((n, i) => ({ id: n.id, r: 38 + n.name.length * 4, x: Math.cos(i * 2.4) * 30 * Math.sqrt(i + 1), y: Math.sin(i * 2.4) * 30 * Math.sqrt(i + 1) }));
  forceSimulation(points).force("charge", forceManyBody().strength(-300)).force("x", forceX().strength(0.05)).force("y", forceY().strength(0.09))
    .force("link", forceLink(edges.map((e) => ({ source: e.source, target: e.target }))).id((d) => (d as { id: string }).id).distance(110).strength(0.5))
    .force("collide", forceCollide<(typeof points)[number]>((d) => d.r)).stop().tick(260);
  return new Map(points.map((p) => [p.id, { x: p.x, y: p.y }]));
}

function Canvas() {
  const [focus, setFocus] = useState<{ id: string; name: string } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [depth, setDepth] = useState(1);
  const [weak, setWeak] = useState(true);
  const [hidden, setHidden] = useState<string[]>(["date"]);
  const [q, setQ] = useState("");
  const { fitView } = useReactFlow();
  const kinds = Object.keys(KIND).filter((k) => !hidden.includes(k));
  const graph = useQuery({ queryKey: ["graph", focus?.id, depth, weak, hidden], queryFn: () => {
    const p = new URLSearchParams({ depth: String(depth), cooccurrence: String(weak), limit: "60" });
    if (focus) p.set("focus", focus.id);
    kinds.forEach((k) => p.append("kinds", k));
    return api.get<{ nodes: GraphNode[]; edges: GraphEdge[] }>(`/graph?${p}`);
  } });
  const suggestions = useQuery({ queryKey: ["entities", q], queryFn: () => api.get<{ id: string; name: string; kind: string }[]>(`/graph/entities?q=${encodeURIComponent(q)}`), enabled: q.trim().length > 1 });
  const detail = useQuery({ queryKey: ["entity", selected], queryFn: () => api.get<{ id: string; name: string; kind: string; aliases: string[]; documents: { id: string; title: string; snippet: string }[] }>(`/graph/entities/${selected}`), enabled: !!selected });
  const positions = useMemo(() => layout(graph.data?.nodes ?? [], graph.data?.edges ?? []), [graph.data]);
  const near = useMemo(() => new Set(graph.data?.edges.filter((e) => e.source === selected || e.target === selected).flatMap((e) => [e.source, e.target])), [graph.data, selected]);
  const nodes: EntityNode[] = (graph.data?.nodes ?? []).map((n) => ({ id: n.id, type: "entity", position: positions.get(n.id) ?? { x: 0, y: 0 }, origin: [0.5, 0.5], ariaLabel: `${n.name}, ${KIND[n.kind].name}`, data: { entity: n, active: n.id === selected, dim: !!selected && n.id !== selected && !near.has(n.id) } }));
  const edges: Edge[] = (graph.data?.edges ?? []).map((e) => { const on = e.source === selected || e.target === selected, strong = e.method === "dependency";
    return { id: e.id, source: e.source, target: e.target, type: "straight", label: strong || on ? e.predicate : undefined, labelStyle: { fill: on ? "#edf1f8" : "#a9b6cc", fontSize: 11 }, labelBgStyle: { fill: "#0d1526" },
      style: { stroke: on ? "#edf1f8" : "#62759c", strokeWidth: strong ? 1.6 : 1, strokeDasharray: strong ? undefined : "4 4", opacity: selected && !on ? 0.2 : 1 }, markerEnd: strong ? { type: MarkerType.ArrowClosed, color: on ? "#edf1f8" : "#62759c" } : undefined }; });
  useEffect(() => { const t = setTimeout(() => fitView({ padding: 0.12, duration: 300, maxZoom: 1.3 }), 60); return () => clearTimeout(t); }, [positions, fitView]);
  const open = (id: string, name: string) => { setFocus({ id, name }); setSelected(id); setQ(""); };
  const links = graph.data?.edges.filter((e) => e.source === selected || e.target === selected) ?? [];
  const name = (id: string) => graph.data?.nodes.find((n) => n.id === id)?.name;
  return (
    <div className="grid h-[calc(100dvh-5rem)] md:h-dvh lg:grid-cols-[1fr_20rem]">
      <div className="flex min-h-0 flex-col">
        <header className="flex flex-wrap items-center gap-x-4 gap-y-3 px-6 pb-3 pt-7"><h1 className="mr-2 text-3xl">Graph</h1>
          <div className="relative"><input type="search" aria-label="Find a person, tool or idea" placeholder="Find a person, tool or idea" className="field w-64 py-1.5" value={q} onChange={(e) => setQ(e.target.value)} />
            {q.trim().length > 1 && suggestions.data && <ul className="absolute z-20 mt-1 w-full overflow-hidden rounded-lg border border-line bg-panel shadow-xl shadow-black/40">{suggestions.data.length ? suggestions.data.map((s) => <li key={s.id}><button type="button" onClick={() => open(s.id, s.name)} className="flex w-full justify-between gap-2 px-3 py-2 text-left hover:bg-raised">{s.name}<span className="text-soft">{s.kind}</span></button></li>) : <li className="px-3 py-2 text-soft">No match</li>}</ul>}</div>
          {focus && <span className="flex items-center gap-2"><span className="text-soft">Around</span> {focus.name}<select aria-label="Steps away" className="field w-auto py-1" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n} {n === 1 ? "step" : "steps"}</option>)}</select><Button variant="ghost" onClick={() => { setFocus(null); setSelected(null); }}>Show all</Button></span>}
          <div className="flex w-full flex-wrap items-center gap-x-1.5 gap-y-1">{Object.entries(KIND).map(([k, v]) => <button key={k} type="button" aria-pressed={!hidden.includes(k)} onClick={() => setHidden((h) => (h.includes(k) ? h.filter((x) => x !== k) : [...h, k]))} className={`flex items-center gap-1.5 rounded-full px-2 py-1 text-sm hover:bg-raised ${hidden.includes(k) ? "opacity-40" : ""}`}><span aria-hidden className="grid h-5 w-5 place-items-center rounded-full text-xs font-bold text-night" style={{ background: v.colour }}>{v.letter}</span>{v.name}</button>)}
            <label className="ml-2 flex cursor-pointer items-center gap-2 text-sm text-soft"><input type="checkbox" checked={weak} onChange={(e) => setWeak(e.target.checked)} className="accent-[#8ab8ff]" />Include “mentioned together”</label></div>
        </header>
        <div className="relative min-h-0 flex-1">{graph.isPending ? <div className="px-6"><Loading /></div> : graph.error ? <div className="px-6"><Failure error={graph.error} /></div> : !nodes.length ? <div className="px-6"><Empty title="No links to draw yet">Add documents that mention people, tools, projects or ideas. RecallX links them as it reads.</Empty></div> :
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} className="dark" minZoom={0.15} nodesConnectable={false} nodesDraggable={false} onNodeClick={(_, n) => setSelected(n.id)} onNodeDoubleClick={(_, n) => open(n.id, (n as EntityNode).data.entity.name)} onPaneClick={() => setSelected(null)}><Background color="#22304a" gap={28} /><Controls showInteractive={false} /></ReactFlow>}</div>
      </div>
      <aside aria-label="Details" className="overflow-y-auto border-line p-5 lg:border-l">{!selected || !detail.data ? <p className="text-soft">Select something to see how it is connected and where it was mentioned. Double-click to centre the graph on it.</p> : <div className="space-y-6">
        <div><h2 className="text-2xl">{detail.data.name}</h2><p className="text-soft">{detail.data.kind}{detail.data.aliases.length > 0 && `, also written ${detail.data.aliases.join(", ")}`}</p>{focus?.id !== selected && <Button className="mt-3" onClick={() => open(detail.data.id, detail.data.name)}>Centre on this</Button>}</div>
        {links.length > 0 && <div><h3 className="mb-2 text-lg">Connections</h3><ul className="space-y-3">{links.map((e) => <li key={e.id}><span>{name(e.source)} <span className="text-soft">{e.predicate}</span> {name(e.target)}</span>{e.evidence && <Link to={`/app/library/${e.document_id}`} className="mt-0.5 block text-sm text-soft hover:text-ink">“{e.evidence}”</Link>}</li>)}</ul></div>}
        <div><h3 className="mb-2 text-lg">Mentioned in</h3><ul className="space-y-2">{detail.data.documents.map((d) => <li key={d.id}><Link to={`/app/library/${d.id}`} className="hover:text-action">{d.title}</Link></li>)}</ul></div></div>}</aside>
    </div>
  );
}
export default function Graph() { return <ReactFlowProvider><Canvas /></ReactFlowProvider>; }
