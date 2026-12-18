import hashlib
import os
import tempfile

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Response
from fastapi.concurrency import run_in_threadpool

from app.core import config
from app.schemas.study import StudyResponse
from app.services import commentary_jobs, llm_service
from app.services.pipeline_service import process_pdf_to_study

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/api/analyze-pdf", response_model=StudyResponse)
async def analyze_pdf(response: Response, file: UploadFile = File(...),
                      condense: bool = Form(False), compact: bool = Form(False)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    os.makedirs("temp", exist_ok=True)
    def save_upload():
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(prefix="upload_", suffix=".pdf", dir="temp", delete=False) as dest:
            try:
                while chunk := file.file.read(1024 * 1024):
                    dest.write(chunk)
                    digest.update(chunk)
            except BaseException:
                os.unlink(dest.name)
                raise
            return dest.name, "pdf:" + digest.hexdigest()

    temp_path, source_id = await run_in_threadpool(save_upload)
    try:
        if condense and config.LLM_CONDENSE_COMMENTARY and llm_service.llm_configured():
            def start_commentary(result):
                job_id = commentary_jobs.submit(result, compact=compact)
                if job_id is not None:
                    response.headers["X-Commentary-Job"] = job_id

            result = await run_in_threadpool(process_pdf_to_study, temp_path, on_built=start_commentary)
        else:
            result = await run_in_threadpool(process_pdf_to_study, temp_path)
        return {**result, "source_id": source_id}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"analyze-pdf failed for {file.filename!r}: {type(exc).__name__}: {exc}")
        raise HTTPException(
            status_code=422,
            detail=f"Could not analyse this PDF ({type(exc).__name__}). Is it a valid, unencrypted PDF?",
        ) from exc
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@router.get("/api/commentary/{job_id}")
def get_commentary(job_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    job = commentary_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Commentary job expired or unknown.")
    return job
