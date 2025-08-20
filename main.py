"""
FastAPI File Parser CRUD API with Progress Tracking
(Updated for Pydantic v2, adds root/health endpoints, safer background DB session)
"""

import os
import io
import json
import uuid
import time
import asyncio
import datetime as dt
from typing import AsyncGenerator, List, Optional

from fastapi import (
    FastAPI,
    UploadFile,
    File,
    BackgroundTasks,
    Depends,
    HTTPException,
    status,
    Response,
    Request,
)
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

from sqlalchemy import (
    create_engine,
    Column,
    String,
    Integer,
    DateTime,
    Enum as SAEnum,
    Text,
    ForeignKey,
    JSON as SAJSON,
)
from sqlalchemy.orm import sessionmaker, declarative_base, relationship, Session

# ---------- Config ----------
UPLOAD_DIR = os.path.abspath("uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./files.db")
REQUIRE_API_KEY = os.getenv("FILE_API_KEY")  # if set, required on mutating endpoints

# ---------- DB Setup ----------
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()

from enum import Enum

class FileStatus(str, Enum):
    uploading = "uploading"
    processing = "processing"
    ready = "ready"
    failed = "failed"

class FileMeta(Base):
    __tablename__ = "files"

    id = Column(String, primary_key=True, index=True)
    filename = Column(String, nullable=False)
    path = Column(String, nullable=False)
    status = Column(SAEnum(FileStatus), default=FileStatus.uploading, nullable=False)
    progress = Column(Integer, default=0, nullable=False)  # 0..100
    created_at = Column(DateTime, default=dt.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow, nullable=False)

    rows = relationship("ParsedRow", back_populates="file", cascade="all, delete-orphan")

class ParsedRow(Base):
    __tablename__ = "parsed_rows"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    file_id = Column(String, ForeignKey("files.id", ondelete="CASCADE"), index=True, nullable=False)
    data = Column(SAJSON().with_variant(Text, "sqlite"), nullable=False)  # store JSON; sqlite uses TEXT

    file = relationship("FileMeta", back_populates="rows")

Base.metadata.create_all(bind=engine)

# ---------- FastAPI App ----------
app = FastAPI(title="File Parser CRUD API with Progress Tracking")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Welcome + health (avoids 404 at /)
@app.get("/")
async def root():
    return {"message": "Welcome to the File Parser API. See /docs for interactive docs."}

@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)

# ---------- Dependencies ----------

def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def require_key(request: Request):
    if not REQUIRE_API_KEY:
        return  # open
    key = request.headers.get("X-API-Key")
    if key != REQUIRE_API_KEY:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

# ---------- Schemas ----------
class FileOut(BaseModel):
    id: str
    filename: str
    status: FileStatus
    progress: int
    created_at: dt.datetime

    # Pydantic v2 style
    model_config = ConfigDict(from_attributes=True)

class ProgressOut(BaseModel):
    file_id: str
    status: FileStatus
    progress: int

# ---------- Helpers ----------
async def _update_progress(db: Session, file_id: str, status: Optional[FileStatus] = None, progress: Optional[int] = None):
    f = db.get(FileMeta, file_id)
    if not f:
        return
    changed = False
    if status and f.status != status:
        f.status = status
        changed = True
    if progress is not None and progress != f.progress:
        f.progress = max(0, min(100, int(progress)))
        changed = True
    if changed:
        db.add(f)
        db.commit()

async def _simulate_latency(seconds: float):
    await asyncio.sleep(seconds)

async def save_file_with_progress(db: Session, filemeta: FileMeta, upfile: UploadFile):
    target_path = filemeta.path
    chunk_size = 1024 * 1024  # 1 MiB
    await _update_progress(db, filemeta.id, status=FileStatus.uploading, progress=0)

    steps = 0
    with open(target_path, "wb") as out:
        while True:
            chunk = await upfile.read(chunk_size)
            if not chunk:
                break
            out.write(chunk)
            steps += 1
            simulated = min(80, int(5 + steps * 5))
            await _update_progress(db, filemeta.id, progress=simulated)
            await _simulate_latency(0.02)

    await _update_progress(db, filemeta.id, progress=80)

async def parse_file_async(file_id: str):
    """Background task: open its own DB session (safer than reusing request session)."""
    db = SessionLocal()
    try:
        meta = db.get(FileMeta, file_id)
        if not meta:
            return
        await _update_progress(db, file_id, status=FileStatus.processing, progress=max(meta.progress, 80))

        ext = os.path.splitext(meta.filename)[1].lower()
        path = meta.path

        total_steps = 20

        def bump(step_idx: int):
            base = 80
            span = 20
            prog = base + int((step_idx / max(1, total_steps)) * span)
            return min(99, prog)

        if ext in (".csv",):
            import pandas as pd
            for i, chunk in enumerate(pd.read_csv(path, chunksize=1000)):
                records = json.loads(chunk.to_json(orient="records"))
                for rec in records:
                    db.add(ParsedRow(file_id=file_id, data=rec))
                db.commit()
                await _update_progress(db, file_id, progress=bump(i + 1))
                await _simulate_latency(0.02)

        elif ext in (".xlsx", ".xlsm", ".xltx", ".xltm"):
            import pandas as pd
            df = pd.read_excel(path)
            records = json.loads(df.to_json(orient="records"))
            slice_size = max(1, len(records) // total_steps)
            for i in range(0, len(records), slice_size):
                sl = records[i:i+slice_size]
                for rec in sl:
                    db.add(ParsedRow(file_id=file_id, data=rec))
                db.commit()
                step = min(total_steps, (i // slice_size) + 1)
                await _update_progress(db, file_id, progress=bump(step))
                await _simulate_latency(0.02)
        else:
            raise ValueError(f"Unsupported file type: {ext or 'unknown'}")

        await _update_progress(db, file_id, progress=100, status=FileStatus.ready)

    except Exception as e:
        await _update_progress(db, file_id, status=FileStatus.failed, progress=0)
        print(f"[parse_file_async] Failed for {file_id}: {e}")
    finally:
        db.close()

# ---------- Routes ----------
@app.post("/files", response_model=FileOut, status_code=201)
async def upload_file(
    background: BackgroundTasks,
    upfile: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: None = Depends(require_key),
):
    file_id = str(uuid.uuid4())
    safe_name = os.path.basename(upfile.filename)
    target_path = os.path.join(UPLOAD_DIR, f"{file_id}__{safe_name}")

    meta = FileMeta(
        id=file_id,
        filename=safe_name,
        path=target_path,
        status=FileStatus.uploading,
        progress=0,
    )
    db.add(meta)
    db.commit()
    db.refresh(meta)

    await save_file_with_progress(db, meta, upfile)
    # IMPORTANT: hand off only the file_id; background opens its own session
    background.add_task(parse_file_async, file_id)

    return meta

@app.get("/files/{file_id}/progress", response_model=ProgressOut)
async def get_progress(file_id: str, db: Session = Depends(get_db)):
    f = db.get(FileMeta, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="File not found")
    return ProgressOut(file_id=f.id, status=f.status, progress=f.progress)

@app.get("/files/{file_id}")
async def get_file_content(file_id: str, db: Session = Depends(get_db)):
    f = db.get(FileMeta, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="File not found")
    if f.status != FileStatus.ready:
        return {"message": "File upload or processing in progress. Please try again later."}

    async def row_stream() -> AsyncGenerator[bytes, None]:
        yield b"["
        first = True
        page = 0
        page_size = 1000
        while True:
            q = db.query(ParsedRow).filter(ParsedRow.file_id == file_id).offset(page * page_size).limit(page_size)
            batch: List[ParsedRow] = q.all()
            if not batch:
                break
            for r in batch:
                if not first:
                    yield b","  
                data_bytes = json.dumps(r.data).encode("utf-8")
                yield data_bytes
                first = False
            page += 1
        yield b"]"

    return StreamingResponse(row_stream(), media_type="application/json")

@app.get("/files", response_model=List[FileOut])
async def list_files(db: Session = Depends(get_db)):
    files = db.query(FileMeta).order_by(FileMeta.created_at.desc()).all()
    return files

@app.delete("/files/{file_id}", status_code=204)
async def delete_file(file_id: str, db: Session = Depends(get_db), _: None = Depends(require_key)):
    f = db.get(FileMeta, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="File not found")
    try:
        if os.path.exists(f.path):
            os.remove(f.path)
    except Exception as e:
        print(f"[delete_file] Could not delete {f.path}: {e}")

    db.delete(f)
    db.commit()
    return Response(status_code=204)

@app.get("/files/{file_id}/events")
async def progress_events(file_id: str, db: Session = Depends(get_db)):
    f = db.get(FileMeta, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="File not found")

    async def event_gen() -> AsyncGenerator[bytes, None]:
        last = None
        while True:
            current = db.get(FileMeta, file_id)
            payload = {
                "file_id": current.id,
                "status": current.status,
                "progress": current.progress,
                "updated_at": current.updated_at.isoformat() if current.updated_at else None,
            }
            blob = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
            if blob != last:
                yield blob
                last = blob
            if current.status in (FileStatus.ready, FileStatus.failed):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_gen(), media_type="text/event-stream")
