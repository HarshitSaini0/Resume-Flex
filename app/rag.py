"""Chunk documents, embed them, and pick what to send to the model."""
import hashlib, math, os, re, threading
from . import db

MODE = os.environ.get("EMBEDDINGS", "local")          # local | off | hash (tests only)
FULL_LIMIT = int(os.environ.get("FULL_CONTEXT_CHARS", "30000"))
TOP_K = int(os.environ.get("TOP_K", "24"))
_model = None
_lock = threading.Lock()


def embed(texts):
    global _model
    if MODE == "off":
        return [None] * len(texts)
    if MODE == "hash":                                 # deterministic stand-in for tests
        out = []
        for t in texts:
            v = [0.0] * 384
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 384] += 1
            n = math.sqrt(sum(x * x for x in v)) or 1
            out.append([x / n for x in v])
        return out
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding
            _model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=os.environ.get("MODEL_DIR", "/models"))
        return [v.tolist() for v in _model.embed(texts, batch_size=16)]


def chunk(text: str, size=900):
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        while len(para) > size:
            cut = para.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            parts.append((cur + "\n\n" + para[:cut]).strip() if cur else para[:cut])
            cur, para = "", para[cut:].strip()
        if cur and len(cur) + len(para) > size:
            parts.append(cur)
            cur = ""
        cur = (cur + "\n\n" + para).strip()
    return parts + ([cur] if cur else [])


def index(doc_id: int, user_id: int, title: str, body: str):
    pieces = chunk(body)
    vectors = embed([f"{title}\n{p}" for p in pieces])
    with db.pool.connection() as c:
        c.execute("DELETE FROM chunks WHERE doc_id=%s", (doc_id,))
        for p, v in zip(pieces, vectors):
            c.execute("INSERT INTO chunks(doc_id,user_id,body,embedding) VALUES(%s,%s,%s,%s::vector)",
                      (doc_id, user_id, p, None if v is None else str(v)))


def context(user_id: int, query: str):
    """Return (text for the prompt, short description of what was used)."""
    docs = db.q("SELECT id,title,kind,body,updated FROM docs WHERE user_id=%s ORDER BY updated DESC", user_id)
    head = lambda d: f"--- {d['kind']}: {d['title']} ({d['updated']:%b %Y}) ---\n"
    total = sum(len(d["body"]) for d in docs)
    if total <= FULL_LIMIT:
        return "\n\n".join(head(d) + d["body"] for d in docs), f"all {len(docs)} documents"

    # Hybrid retrieval: keyword and vector rankings merged with reciprocal rank fusion.
    scores: dict[int, float] = {}
    words = list(dict.fromkeys(re.findall(r"[a-z][a-z0-9]{2,}", query.lower())))[:80]
    rankings = []
    if words:
        tsq = " | ".join(words)
        rankings.append(db.q(
            "SELECT id FROM chunks WHERE user_id=%s AND tsv @@ to_tsquery('english',%s) "
            "ORDER BY ts_rank(tsv,to_tsquery('english',%s)) DESC LIMIT 60", user_id, tsq, tsq))
    vec = embed([query[:4000]])[0]
    if vec is not None:
        rankings.append(db.q(
            "SELECT id FROM chunks WHERE user_id=%s AND embedding IS NOT NULL "
            "ORDER BY embedding <=> %s::vector LIMIT 60", user_id, str(vec)))
    for ranking in rankings:
        for pos, row in enumerate(ranking):
            scores[row["id"]] = scores.get(row["id"], 0) + 1 / (60 + pos)
    ids = sorted(scores, key=scores.get, reverse=True)[:TOP_K]

    # The newest old resume is always sent whole so employment history is never lost.
    base = next((d for d in docs if d["kind"] == "Old resume"), docs[0])
    out = head(base) + base["body"][:FULL_LIMIT]
    by_id = {d["id"]: d for d in docs}
    for r in db.q("SELECT doc_id,body FROM chunks WHERE id = ANY(%s) AND doc_id<>%s ORDER BY doc_id,id",
                  ids, base["id"]):
        out += "\n\n" + head(by_id[r["doc_id"]]) + r["body"]
    return out, f"retrieved the {len(ids)} most relevant passages from {len(docs)} documents"
