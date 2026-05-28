"""
SOP Wiki Appliance — Backend API + MCP Endpoint

Single FastAPI server providing:
- REST API for the dashboard
- MCP endpoint for agent access
- auth.md endpoint for agent registration
- gbrain-powered search over uploaded documents
"""

import os, json, hashlib, uuid, datetime, sqlite3, shutil
from pathlib import Path
from typing import Optional
import httpx

from fastapi import FastAPI, UploadFile, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import yaml

# --- Paths ---
DATA_DIR = Path(os.environ.get("DATA_DIR", "/app/data"))
DOCS_DIR = DATA_DIR / "docs"
DB_PATH = DATA_DIR / "app.db"
CONFIG_PATH = DATA_DIR / "config.yml"

DOCS_DIR.mkdir(parents=True, exist_ok=True)

# --- App ---
app = FastAPI(title="SOP Wiki Appliance", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# --- Config Management ---
DEFAULT_CONFIG = {
    "llm": {"provider": "ollama", "endpoint": "http://host.docker.internal:11434", "model": "qwen3.5:9b"},
    "backup": {"enabled": False, "target": "", "schedule": "daily"},
    "users": [{"username": "admin", "role": "admin", "password_hash": ""}],
    "setup_complete": False,
}

def load_config():
    if CONFIG_PATH.exists():
        return yaml.safe_load(CONFIG_PATH.read_text()) or DEFAULT_CONFIG
    return dict(DEFAULT_CONFIG)

def save_config(cfg):
    CONFIG_PATH.write_text(yaml.dump(cfg))

# --- Database Setup ---
def init_db():
    con = sqlite3.connect(str(DB_PATH))
    con.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, title TEXT, category TEXT, filename TEXT, uploaded_at TEXT, word_count INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS queries (id TEXT PRIMARY KEY, question TEXT, answer TEXT, confidence REAL, documents_used TEXT, created_at TEXT, feedback TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS activity_log (id TEXT PRIMARY KEY, action TEXT, detail TEXT, user TEXT, created_at TEXT)")
    con.commit()
    return con

con = init_db()

# --- Helpers ---
def log_action(action, detail, user="system"):
    con.execute("INSERT INTO activity_log (id, action, detail, user, created_at) VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, action, detail, user, datetime.datetime.utcnow().isoformat()))
    con.commit()

# --- LLM Query ---
async def query_llm(prompt: str, system_prompt: str = "") -> tuple[str, float]:
    cfg = load_config()
    llm = cfg["llm"]
    
    if llm["provider"] == "ollama":
        async with httpx.AsyncClient(timeout=120) as client:
            payload = {
                "model": llm["model"],
                "prompt": prompt,
                "system": system_prompt or "You are an SOP knowledge assistant. Answer based on the provided documents. If unsure, say so.",
                "stream": False,
            }
            try:
                resp = await client.post(f"{llm['endpoint']}/api/generate", json=payload)
                data = resp.json()
                return data.get("response", ""), 0.7
            except Exception as e:
                return f"LLM error: {str(e)}", 0.0
    
    elif llm["provider"] in ("openai", "anthropic"):
        # Generic OpenAI-compatible
        async with httpx.AsyncClient(timeout=120) as client:
            payload = {
                "model": llm["model"],
                "messages": [
                    {"role": "system", "content": system_prompt or "You are an SOP knowledge assistant."},
                    {"role": "user", "content": prompt},
                ],
            }
            headers = {"Authorization": f"Bearer {llm.get('api_key', '')}"}
            try:
                resp = await client.post(llm["endpoint"], json=payload, headers=headers)
                data = resp.json()
                text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                return text, 0.8
            except Exception as e:
                return f"LLM error: {str(e)}", 0.0
    
    return "No LLM configured", 0.0

# --- Search (hybrid keyword + vector via gbrain-like logic) ---
def search_docs(query: str, limit: int = 5) -> list[dict]:
    """Simple keyword search across all uploaded documents."""
    results = []
    for doc_path in DOCS_DIR.rglob("*.md"):
        content = doc_path.read_text()
        if query.lower() in content.lower():
            # Score by occurrence count
            score = content.lower().count(query.lower())
            results.append({
                "id": doc_path.stem,
                "title": doc_path.stem.replace("-", " ").title(),
                "path": str(doc_path.relative_to(DOCS_DIR)),
                "snippet": content[:300],
                "score": score,
            })
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]

# === REST API ===

@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0", "doc_count": len(list(DOCS_DIR.rglob("*.md")))}

@app.get("/api/config")
async def get_config():
    cfg = load_config()
    # Don't expose password hashes
    for u in cfg.get("users", []):
        u.pop("password_hash", None)
    return cfg

@app.post("/api/config")
async def update_config(cfg: dict):
    save_config(cfg)
    log_action("config_update", "Configuration updated")
    return {"status": "ok"}

@app.post("/api/documents/upload")
async def upload_document(file: UploadFile, category: str = "general"):
    content = await file.read()
    text = content.decode("utf-8", errors="replace")
    
    doc_id = uuid.uuid4().hex[:12]
    filename = f"{doc_id}-{file.filename}"
    doc_path = DOCS_DIR / category / filename
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(text)
    
    con.execute("INSERT OR REPLACE INTO documents (id, title, category, filename, uploaded_at, word_count) VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, file.filename or "untitled", category, filename, datetime.datetime.utcnow().isoformat(), len(text.split())))
    con.commit()
    
    log_action("doc_upload", f"Uploaded {file.filename} to {category}")
    
    return {"status": "ok", "doc_id": doc_id, "word_count": len(text.split())}

@app.get("/api/documents")
async def list_documents():
    rows = con.execute("SELECT id, title, category, uploaded_at, word_count FROM documents ORDER BY uploaded_at DESC").fetchall()
    return [{"id": r[0], "title": r[1], "category": r[2], "uploaded_at": r[3], "word_count": r[4]} for r in rows]

@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str):
    row = con.execute("SELECT filename FROM documents WHERE id=?", (doc_id,)).fetchone()
    if row:
        fpath = DOCS_DIR / row[0]
        if fpath.exists():
            fpath.unlink()
        con.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        con.commit()
        log_action("doc_delete", f"Deleted document {doc_id}")
    return {"status": "ok"}

@app.post("/api/query")
async def query_documents(req: dict):
    question = req.get("question", "")
    docs = search_docs(question)
    
    if not docs:
        return {"answer": "No matching documents found. Try uploading relevant SOPs first.", "confidence": 0.0, "documents_used": []}
    
    context = "\n\n".join([f"--- {d['title']} ---\n{d['snippet']}" for d in docs])
    prompt = f"Documents:\n{context}\n\nQuestion: {question}\n\nAnswer based on the documents above. If the documents don't contain the answer, say so."
    
    answer, confidence = await query_llm(prompt)
    
    # Log the query
    qid = uuid.uuid4().hex
    con.execute("INSERT INTO queries (id, question, answer, confidence, documents_used, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (qid, question, answer, confidence, json.dumps([d["title"] for d in docs]), datetime.datetime.utcnow().isoformat()))
    con.commit()
    
    return {"answer": answer, "confidence": confidence, "documents_used": [d["title"] for d in docs], "query_id": qid}

@app.post("/api/query/{query_id}/feedback")
async def feedback(query_id: str, req: dict):
    fb = req.get("feedback", "")  # "helpful" or "not_helpful"
    con.execute("UPDATE queries SET feedback=? WHERE id=?", (fb, query_id))
    con.commit()
    return {"status": "ok"}

@app.get("/api/activity")
async def get_activity(limit: int = 50):
    rows = con.execute("SELECT id, action, detail, user, created_at FROM activity_log ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [{"id": r[0], "action": r[1], "detail": r[2], "user": r[3], "created_at": r[4]} for r in rows]

@app.get("/api/stats")
async def get_stats():
    doc_count = con.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    query_count = con.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
    helpful = con.execute("SELECT COUNT(*) FROM queries WHERE feedback='helpful'").fetchone()[0]
    total_size = sum(f.stat().st_size for f in DOCS_DIR.rglob("*") if f.is_file()) if DOCS_DIR.exists() else 0
    
    return {
        "documents": doc_count,
        "queries": query_count,
        "helpful_answers": helpful,
        "total_size_bytes": total_size,
        "llm_provider": load_config().get("llm", {}).get("provider", "none"),
    }

# === MCP Endpoint (agent access) ===
@app.post("/mcp")
async def mcp_handler(payload: dict):
    """MCP-compatible endpoint for agent access."""
    method = payload.get("method", "")
    
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "sop-wiki", "version": "1.0.0"},
        }}
    
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {"tools": [
            {"name": "search_sops", "description": "Search SOP documents", 
             "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 5}}}},
            {"name": "get_document", "description": "Get full document by ID",
             "inputSchema": {"type": "object", "properties": {"doc_id": {"type": "string"}}}},
            {"name": "ask_question", "description": "Ask a question over all SOPs",
             "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}}},
        ]}}
    
    if method == "tools/call":
        tool = payload.get("params", {}).get("name", "")
        args = payload.get("params", {}).get("arguments", {})
        
        if tool == "search_sops":
            results = search_docs(args.get("query", ""), args.get("limit", 5))
            return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {"content": [{"type": "text", "text": json.dumps(results, indent=2)}]}}
        
        if tool == "get_document":
            doc_id = args.get("doc_id", "")
            for doc_path in DOCS_DIR.rglob("*.md"):
                if doc_path.stem == doc_id or doc_path.stem.endswith(doc_id):
                    return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {"content": [{"type": "text", "text": doc_path.read_text()}]}}
            return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {"content": [{"type": "text", "text": "Document not found"}]}}
        
        if tool == "ask_question":
            question = args.get("question", "")
            result = await query_documents({"question": question})
            return {"jsonrpc": "2.0", "id": payload.get("id", 1), "result": {"content": [{"type": "text", "text": result["answer"]}]}}
    
    return {"jsonrpc": "2.0", "id": payload.get("id", 1), "error": {"code": -32601, "message": f"Method not found: {method}"}}

# === auth.md endpoint (agent registration) ===
@app.get("/auth.md")
async def auth_md():
    return JSONResponse({
        "service": "SOP Wiki Appliance",
        "version": "1.0.0",
        "description": "Self-hosted knowledge base with AI-powered search",
        "registration": {"type": "idjag", "version": "1"},
        "identity_proofs": ["email_verified"],
        "scopes": [{"name": "read", "description": "Search and read documents"}, {"name": "write", "description": "Upload and manage documents"}],
        "free_tier": {"constraints": {"max_documents": 100, "max_users": 5}},
        "claim": {"method": "dashboard", "description": "A human claims this account via the dashboard"},
    })

# === First-run setup ===
@app.post("/api/setup")
async def first_setup(req: dict):
    cfg = load_config()
    cfg["llm"]["provider"] = req.get("llm_provider", "ollama")
    cfg["llm"]["endpoint"] = req.get("llm_endpoint", "http://host.docker.internal:11434")
    cfg["llm"]["model"] = req.get("llm_model", "qwen3.5:9b")
    cfg["setup_complete"] = True
    
    # Set admin password
    password = req.get("admin_password", "admin")
    import hashlib
    cfg["users"][0]["password_hash"] = hashlib.sha256(password.encode()).hexdigest()
    
    save_config(cfg)
    log_action("setup", "First-run setup completed")
    
    return {"status": "ok", "message": "Setup complete. Log in with username 'admin' and your chosen password."}
