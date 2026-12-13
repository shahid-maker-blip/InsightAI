from pathlib import Path
from datetime import datetime
import os, json, shutil, uuid

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv

from pypdf import PdfReader
from docx import Document as DocxDocument
import httpx

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
load_dotenv(PROJECT_DIR / ".env")

# Serverless hosts (e.g. Vercel) only allow writing to /tmp, so default there when running on one.
DATA_DIR = Path(os.getenv("DATA_DIR") or ("/tmp/insightai" if os.getenv("VERCEL") else PROJECT_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "insightai.db"

# Optional hosted Postgres (e.g. Neon) via DATABASE_URL; falls back to local SQLite.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
    if DATABASE_URL.startswith("postgresql://"):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

class StoredDocument(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    stored_name = Column(String(255), nullable=False)
    extracted_text = Column(Text, default="")
    summary = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, nullable=True)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class SavedSummary(Base):
    __tablename__ = "saved_summaries"
    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, nullable=True)
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="InsightAI", description="AI-powered document intelligence workspace")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory=PROJECT_DIR / "static"), name="static")

class AskRequest(BaseModel):
    question: str
    document_id: int | None = None

class SummaryRequest(BaseModel):
    document_id: int

class SaveSummaryRequest(BaseModel):
    title: str
    content: str
    document_id: int | None = None

def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        doc = DocxDocument(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    if suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError("Supported formats are PDF, DOCX, and TXT.")

def clean_setting(value: str) -> str:
    """Normalize env values pasted from chats/docs: lookalike dashes, quotes, invisible spaces."""
    for ch in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
        value = value.replace(ch, "-")
    value = value.replace("\u200b", "").replace("\ufeff", "").replace("\u00a0", " ")
    return value.strip().strip('"').strip("'").strip()

async def call_ai(prompt: str) -> str:
    provider = clean_setting(os.getenv("AI_PROVIDER", "ollama")).lower()
    if provider == "openai":
        api_key = clean_setting(os.getenv("OPENAI_API_KEY", ""))
        if not api_key:
            raise HTTPException(503, "OPENAI_API_KEY is missing. Add it to your .env file.")
        model = clean_setting(os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
        base_url = clean_setting(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3}
            )
        if response.is_error:
            raise HTTPException(502, f"AI provider error: {response.text[:500]}")
        return response.json()["choices"][0]["message"]["content"].strip()

    host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    async with httpx.AsyncClient(timeout=180) as client:
        try:
            response = await client.post(
                f"{host.rstrip('/')}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(503, f"Could not reach Ollama at {host}. Start Ollama and pull {model}. Details: {exc}")
    return response.json().get("response", "").strip()

@app.get("/", response_class=HTMLResponse)
def home():
    return (PROJECT_DIR / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/health")
def health():
    provider = clean_setting(os.getenv("AI_PROVIDER", "ollama")).lower()
    info = {"status": "ok", "app": "InsightAI", "provider": provider,
            "database": "postgres" if DATABASE_URL else "sqlite"}
    if provider == "openai":
        info["model"] = clean_setting(os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
        info["api_host"] = clean_setting(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).split("/")[2]
    return info

@app.get("/api/documents")
def list_documents():
    db = SessionLocal()
    try:
        docs = db.query(StoredDocument).order_by(StoredDocument.created_at.desc()).all()
        return [{"id": d.id, "filename": d.filename, "summary": d.summary,
                 "created_at": d.created_at.isoformat() if d.created_at else None,
                 "characters": len(d.extracted_text or "")} for d in docs]
    finally:
        db.close()

@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt"}:
        raise HTTPException(400, "Only PDF, DOCX, and TXT files are supported.")
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    destination = UPLOAD_DIR / stored_name
    try:
        with destination.open("wb") as output:
            shutil.copyfileobj(file.file, output)
        text = extract_text(destination)
        if not text.strip():
            raise HTTPException(422, "No readable text was found in this document.")
        db = SessionLocal()
        record = StoredDocument(filename=file.filename, stored_name=stored_name, extracted_text=text)
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"id": record.id, "filename": record.filename, "characters": len(text)}
    except HTTPException:
        if destination.exists(): destination.unlink()
        raise
    except Exception as exc:
        if destination.exists(): destination.unlink()
        raise HTTPException(400, f"Could not process file: {exc}")
    finally:
        await file.close()
        if 'db' in locals(): db.close()

@app.post("/api/summarize")
async def summarize(request: SummaryRequest):
    db = SessionLocal()
    try:
        doc = db.query(StoredDocument).filter(StoredDocument.id == request.document_id).first()
        if not doc: raise HTTPException(404, "Document not found.")
        prompt = (
            "You are a careful document analyst. Summarize the source accurately. "
            "Use headings: Overview, Key Points, Important Details, and Action Items. "
            "Do not invent facts. If information is missing, say so.\n\n"
            f"DOCUMENT:\n{doc.extracted_text[:24000]}"
        )
        result = await call_ai(prompt)
        doc.summary = result
        saved = SavedSummary(document_id=doc.id, title=f"Summary - {doc.filename}", content=result)
        db.add(saved)
        db.commit()
        db.refresh(saved)
        return {"document_id": doc.id, "summary_id": saved.id, "summary": result}
    finally:
        db.close()

@app.get("/api/summaries")
def list_summaries():
    db = SessionLocal()
    try:
        items = db.query(SavedSummary).order_by(SavedSummary.created_at.desc()).all()
        return [{"id": s.id, "document_id": s.document_id, "title": s.title,
                 "content": s.content, "created_at": s.created_at.isoformat() if s.created_at else None}
                for s in items]
    finally:
        db.close()

@app.post("/api/summaries")
def save_summary(request: SaveSummaryRequest):
    title = request.title.strip() or "Untitled summary"
    content = request.content.strip()
    if not content:
        raise HTTPException(400, "Summary content cannot be empty.")
    db = SessionLocal()
    try:
        if request.document_id is not None:
            doc = db.query(StoredDocument).filter(StoredDocument.id == request.document_id).first()
            if not doc:
                raise HTTPException(404, "Document not found.")
        item = SavedSummary(document_id=request.document_id, title=title[:255], content=content)
        db.add(item)
        db.commit()
        db.refresh(item)
        return {"id": item.id, "title": item.title, "content": item.content,
                "created_at": item.created_at.isoformat() if item.created_at else None}
    finally:
        db.close()

@app.get("/api/summaries/{summary_id}")
def get_summary(summary_id: int):
    db = SessionLocal()
    try:
        item = db.query(SavedSummary).filter(SavedSummary.id == summary_id).first()
        if not item:
            raise HTTPException(404, "Saved summary not found.")
        return {"id": item.id, "document_id": item.document_id, "title": item.title,
                "content": item.content, "created_at": item.created_at.isoformat() if item.created_at else None}
    finally:
        db.close()

@app.get("/api/summaries/{summary_id}/export")
def export_summary(summary_id: int, format: str = "txt"):
    from fastapi.responses import Response
    from io import BytesIO
    db = SessionLocal()
    try:
        item = db.query(SavedSummary).filter(SavedSummary.id == summary_id).first()
        if not item:
            raise HTTPException(404, "Saved summary not found.")
        safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in item.title).strip() or "summary"
        if format == "txt":
            return Response(item.content, media_type="text/plain; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{safe_name}.txt"'})
        if format == "docx":
            buffer = BytesIO()
            document = DocxDocument()
            document.add_heading(item.title, 0)
            document.add_paragraph(f"Generated: {item.created_at:%Y-%m-%d %H:%M}" if item.created_at else "")
            for paragraph in item.content.splitlines():
                document.add_paragraph(paragraph)
            document.save(buffer)
            return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            headers={"Content-Disposition": f'attachment; filename="{safe_name}.docx"'})
        if format == "pdf":
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
            from reportlab.lib.units import inch
            from xml.sax.saxutils import escape
            buffer = BytesIO()
            pdf = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=0.7*inch, leftMargin=0.7*inch,
                                    topMargin=0.7*inch, bottomMargin=0.7*inch)
            styles = getSampleStyleSheet()
            story = [Paragraph(escape(item.title), styles["Title"]), Spacer(1, 12)]
            for paragraph in item.content.splitlines():
                if paragraph.strip():
                    story.append(Paragraph(escape(paragraph), styles["BodyText"]))
                    story.append(Spacer(1, 6))
            pdf.build(story)
            return Response(buffer.getvalue(), media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="{safe_name}.pdf"'})
        raise HTTPException(400, "Export format must be txt, docx, or pdf.")
    finally:
        db.close()

@app.delete("/api/summaries/{summary_id}")
def delete_summary(summary_id: int):
    db = SessionLocal()
    try:
        item = db.query(SavedSummary).filter(SavedSummary.id == summary_id).first()
        if not item:
            raise HTTPException(404, "Saved summary not found.")
        db.delete(item)
        db.commit()
        return {"message": "Summary deleted."}
    finally:
        db.close()

@app.post("/api/ask")
async def ask(request: AskRequest):
    question = request.question.strip()
    if not question: raise HTTPException(400, "Please enter a question.")
    db = SessionLocal()
    try:
        context = ""
        if request.document_id is not None:
            doc = db.query(StoredDocument).filter(StoredDocument.id == request.document_id).first()
            if not doc: raise HTTPException(404, "Document not found.")
            context = f"\n\nDOCUMENT CONTEXT:\n{doc.extracted_text[:20000]}"
        prompt = (
            "Answer the user's question clearly and accurately. When document context is supplied, "
            "base the answer on it, distinguish facts from uncertainty, and do not make up details. "
            "If the answer is not in the document, say that.\n"
            f"{context}\n\nQUESTION: {question}"
        )
        answer = await call_ai(prompt)
        db.add(ChatMessage(document_id=request.document_id, role="user", content=question))
        db.add(ChatMessage(document_id=request.document_id, role="assistant", content=answer))
        db.commit()
        return {"answer": answer}
    finally:
        db.close()

@app.get("/api/documents/{document_id}")
def get_document(document_id: int):
    db = SessionLocal()
    try:
        doc = db.query(StoredDocument).filter(StoredDocument.id == document_id).first()
        if not doc: raise HTTPException(404, "Document not found.")
        return {"id": doc.id, "filename": doc.filename, "text": doc.extracted_text,
                "summary": doc.summary}
    finally:
        db.close()

@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int):
    db = SessionLocal()
    try:
        doc = db.query(StoredDocument).filter(StoredDocument.id == document_id).first()
        if not doc: raise HTTPException(404, "Document not found.")
        path = UPLOAD_DIR / doc.stored_name
        if path.exists(): path.unlink()
        db.query(ChatMessage).filter(ChatMessage.document_id == document_id).delete()
        db.query(SavedSummary).filter(SavedSummary.document_id == document_id).update({SavedSummary.document_id: None})
        db.delete(doc)
        db.commit()
        return {"message": "Document deleted."}
    finally:
        db.close()
