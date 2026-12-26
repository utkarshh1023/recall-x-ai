"""Graph storage and traversal in the relational database.

Why not Neo4j: a personal graph has thousands of nodes, queries go two or three hops, and edges
must vanish in the same transaction as the document that produced them. Recursive SQL covers all
three without a second database to run, back up and keep consistent.
"""
import re
from collections import defaultdict
from difflib import SequenceMatcher

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session

from app.knowledge_graph.extraction import Mention, extract
from app.models import Document, DocumentChunk, Entity, EntityMention, Relationship


def _resolve(db: Session, user_id: str, mention: Mention, known: dict[str, Entity]) -> Entity:
    """Entity resolution: exact key, then unique first/last name, then near-identical spelling."""
    if hit := known.get(mention.key):
        return hit
    same_kind = [e for e in {id(e): e for e in known.values()}.values() if e.kind == mention.kind]
    match = None
    if mention.kind == "person" and " " not in mention.key:
        full = [e for e in same_kind if mention.key in e.key.split()]
        match = full[0] if len(full) == 1 else None
    if not match and mention.kind != "date" and len(mention.key) >= 7:
        digits = re.findall(r"\d+", mention.key)
        match = next((e for e in same_kind if re.findall(r"\d+", e.key) == digits
                      and SequenceMatcher(None, e.key, mention.key).ratio() >= 0.93), None)
    if match:
        if mention.name != match.name and mention.name not in match.aliases:
            match.aliases = [*match.aliases, mention.name]
        known[mention.key] = match
        return match
    entity = Entity(user_id=user_id, key=mention.key[:300], name=mention.name[:300], kind=mention.kind)
    db.add(entity)
    db.flush()
    known[mention.key] = entity
    return entity


def build_for_document(db: Session, document: Document, chunks: list[DocumentChunk]) -> int:
    known = {e.key: e for e in db.scalars(select(Entity).where(Entity.user_id == document.user_id))}
    extractions = [(c, extract(c.text)) for c in chunks]
    # Resolve long names first so that a bare "Priya" can attach to "Priya Sharma" in the same document.
    mentions = {m.key: m for _, x in extractions for m, _ in x.mentions.values()}
    ids = {m.key: _resolve(db, document.user_id, m, known).id
           for m in sorted(mentions.values(), key=lambda m: -len(m.key))}
    for chunk, found in extractions:
        counts: dict[str, int] = defaultdict(int)
        for mention, count in found.mentions.values():
            counts[ids[mention.key]] += count
        db.add_all(EntityMention(entity_id=i, chunk_id=chunk.id, document_id=document.id, count=n)
                   for i, n in counts.items())
        db.add_all(Relationship(user_id=document.user_id, source_id=ids[r.source], target_id=ids[r.target],
                                predicate=r.predicate[:80], method=r.method, confidence=r.confidence,
                                evidence=r.evidence, document_id=document.id, chunk_id=chunk.id)
                   for r in found.relations if ids[r.source] != ids[r.target])
    db.flush()
    return len(set(ids.values()))


def prune_orphans(db: Session, user_id: str) -> None:
    db.execute(delete(Entity).where(
        Entity.user_id == user_id, ~select(EntityMention).where(EntityMention.entity_id == Entity.id).exists()))


def neighbourhood_ids(db: Session, user_id: str, start: str, depth: int) -> dict[str, int]:
    """Breadth-first expansion with a recursive CTE; returns entity id -> distance."""
    rows = db.execute(text("""
        WITH RECURSIVE edges(a, b) AS (
            SELECT source_id, target_id FROM relationships WHERE user_id = :u
            UNION SELECT target_id, source_id FROM relationships WHERE user_id = :u
        ), walk(id, depth) AS (
            SELECT CAST(:s AS VARCHAR(36)), 0
            UNION SELECT e.b, w.depth + 1 FROM walk w JOIN edges e ON e.a = w.id WHERE w.depth < :d
        ) SELECT id, MIN(depth) FROM walk GROUP BY id"""), {"u": user_id, "s": start, "d": depth})
    return {r[0]: r[1] for r in rows}


def graph(db: Session, user_id: str, *, focus: str | None = None, depth: int = 1, kinds: list[str] | None = None,
          limit: int = 60, include_cooccurrence: bool = True) -> dict:
    weight = func.sum(EntityMention.count).label("mentions")
    docs = func.count(func.distinct(EntityMention.document_id)).label("documents")
    query = (select(Entity, weight, docs).join(EntityMention, EntityMention.entity_id == Entity.id)
             .where(Entity.user_id == user_id).group_by(Entity.id).order_by(docs.desc(), weight.desc(), Entity.name))
    distance = {}
    if focus:
        distance = neighbourhood_ids(db, user_id, focus, depth)
        query = query.where(Entity.id.in_(distance))
    if kinds:
        query = query.where(or_(Entity.kind.in_(kinds), Entity.id == focus) if focus else Entity.kind.in_(kinds))
    rows = db.execute(query).all()
    rows = sorted(rows, key=lambda r: distance.get(r[0].id, 0))[:limit]
    nodes = [{"id": e.id, "name": e.name, "kind": e.kind, "aliases": e.aliases, "mentions": int(m), "documents": d,
              "distance": distance.get(e.id)} for e, m, d in rows]
    ids = {n["id"] for n in nodes}
    edges: dict[tuple, dict] = {}
    relations = select(Relationship).where(Relationship.user_id == user_id, Relationship.source_id.in_(ids),
                                           Relationship.target_id.in_(ids))
    if not include_cooccurrence:
        relations = relations.where(Relationship.method != "cooccurrence")
    for r in db.scalars(relations):
        pair = (r.source_id, r.target_id) if r.method == "dependency" else tuple(sorted((r.source_id, r.target_id)))
        edge = edges.setdefault((*pair, r.predicate), {
            "id": r.id, "source": pair[0], "target": pair[1], "predicate": r.predicate, "method": r.method,
            "confidence": r.confidence, "evidence": r.evidence, "document_id": r.document_id, "weight": 0})
        edge["weight"] += 1
    return {"nodes": nodes, "edges": list(edges.values())}


def shortest_path(db: Session, user_id: str, a: str, b: str, max_depth: int = 5) -> list[str]:
    """Plain BFS in Python: only the frontier is loaded, and it stops at the first hit."""
    parent, frontier = {a: None}, [a]
    for _ in range(max_depth):
        if not frontier or b in parent:
            break
        nxt = []
        for r in db.scalars(select(Relationship).where(
                Relationship.user_id == user_id,
                or_(Relationship.source_id.in_(frontier), Relationship.target_id.in_(frontier)))):
            for here, there in ((r.source_id, r.target_id), (r.target_id, r.source_id)):
                if here in parent and there not in parent:
                    parent[there] = here
                    nxt.append(there)
        frontier = nxt
    if b not in parent:
        return []
    path, node = [], b
    while node:
        path.append(node)
        node = parent[node]
    return path[::-1]


def related_terms(db: Session, user_id: str, query: str, limit: int = 4) -> list[str]:
    """Query expansion: names strongly linked to the entities mentioned in the query."""
    keys = [m.key for m, _ in extract(query).mentions.values()]
    if not keys:
        return []
    ids = list(db.scalars(select(Entity.id).where(Entity.user_id == user_id, Entity.key.in_(keys))))
    if not ids:
        return []
    score: dict[str, float] = defaultdict(float)
    for r in db.scalars(select(Relationship).where(
            Relationship.user_id == user_id, or_(Relationship.source_id.in_(ids), Relationship.target_id.in_(ids)))):
        other = r.target_id if r.source_id in ids else r.source_id
        if other not in ids:
            score[other] += r.confidence
    best = sorted(score, key=score.get, reverse=True)[:limit]
    names = {e.id: e.name for e in db.scalars(select(Entity).where(Entity.id.in_(best), Entity.kind != "date"))}
    return [names[i] for i in best if i in names]
