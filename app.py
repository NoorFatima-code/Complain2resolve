"""FastAPI backend and production static-file host for scomplain2resolve."""

import os
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from starlette.background import BackgroundTask
from starlette.staticfiles import StaticFiles

from services.application_generator import URDU, generate_application
from services.complaint_pipeline import classify_complaint
from services.demo_tracker import create_demo_reference
from services.guidance import calculate_document_readiness, get_priority
from services.knowledge_base import get_department
from services.llm_adapter import classify_with_llm
from services.pdf_generator import clear_previous_pdfs, generate_pdf
from services.privacy import validate_no_sensitive_identifier

load_dotenv()
clear_previous_pdfs()

ROOT = Path(__file__).resolve().parent
WEB_DIST = ROOT / "web" / "dist"
SUPPORTED_CATEGORIES = {"electricity", "gas", "nadra"}
FEEDBACK_COUNTS: dict[str, dict[str, int]] = {
    category: {"helpful": 0, "not_helpful": 0}
    for category in SUPPORTED_CATEGORIES
}

app = FastAPI(title="scomplain2resolve API", version="1.0.0")


class AnalysisRequest(BaseModel):
    complaint: str = Field(min_length=1, max_length=4000)
    use_ai: bool = False

    @field_validator("complaint")
    @classmethod
    def reject_sensitive_identifiers(cls, value: str) -> str:
        return validate_no_sensitive_identifier(value)


class ApplicationRequest(BaseModel):
    complaint: str = Field(min_length=1, max_length=4000)
    category: Literal["electricity", "gas", "nadra"]
    applicant_name: str = Field(default="", max_length=120)
    applicant_address: str = Field(default="", max_length=500)
    language: Literal["اردو", "English"] = URDU

    @field_validator("complaint", "applicant_name", "applicant_address")
    @classmethod
    def reject_sensitive_identifiers(cls, value: str) -> str:
        return validate_no_sensitive_identifier(value)


class PdfRequest(BaseModel):
    application: str = Field(min_length=1, max_length=20000)
    language: Literal["اردو", "English"] = URDU

    @field_validator("application")
    @classmethod
    def reject_sensitive_identifiers(cls, value: str) -> str:
        return validate_no_sensitive_identifier(value)


class DemoRequest(BaseModel):
    category: Literal["electricity", "gas", "nadra"]


class ReadinessRequest(BaseModel):
    category: Literal["electricity", "gas", "nadra"]
    checked_items: list[int] = Field(default_factory=list, max_length=100)
    complaint: str = Field(default="", max_length=4000)
    issue_type: str = Field(default="general_complaint", max_length=100)


class RouteExportRequest(BaseModel):
    complaint: str = Field(min_length=1, max_length=4000)
    category: Literal["electricity", "gas", "nadra"]
    issue_type: str = Field(default="general_complaint", max_length=100)

    @field_validator("complaint")
    @classmethod
    def reject_sensitive_identifiers(cls, value: str) -> str:
        return validate_no_sensitive_identifier(value)


class FeedbackRequest(BaseModel):
    helpful: bool
    category: Literal["electricity", "gas", "nadra"]


class FollowUpRequest(BaseModel):
    category: Literal["electricity", "gas", "nadra"]
    start_date: date | None = None


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "ai_available": "true" if bool(os.getenv("LLM_API_KEY")) else "false",
    }


@app.post("/api/analyze")
def analyze(payload: AnalysisRequest) -> dict:
    result = classify_complaint(payload.complaint)
    if (
        payload.use_ai
        and os.getenv("LLM_API_KEY")
        and not result["category"]
        and payload.complaint.strip()
    ):
        suggestion = classify_with_llm(payload.complaint)
        if suggestion:
            result.update(
                category=suggestion["category"],
                issue_type="general_complaint",
                issue="general complaint",
                reason="Optional AI suggested a supported service. Verify the recommended route.",
                confidence=0.7,
                confidence_source="AI-assisted suggestion; verify before submission",
            )
    if not result["category"]:
        return {"analysis": result, "department": None}

    department = get_department(result["category"])
    return {
        "analysis": result,
        "department": department,
        "confidence_note": result.get("confidence_source", "Local keyword matching")
        + "; this score is heuristic, not a probability.",
        "priority": get_priority(result["issue_type"], payload.complaint),
    }


@app.post("/api/application")
def application_preview(payload: ApplicationRequest) -> dict[str, str]:
    department = get_department(payload.category)
    return {
        "application": generate_application(
            applicant_name=payload.applicant_name,
            applicant_address=payload.applicant_address,
            complaint=payload.complaint,
            department=department["authority"],
            issue=classify_complaint(payload.complaint).get("issue")
            or "general complaint",
            language=payload.language,
        )
    }


@app.post("/api/pdf")
def application_pdf(payload: PdfRequest) -> FileResponse:
    try:
        pdf_path = generate_pdf(payload.application, payload.language)
    except (RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename="scomplain2resolve-application.pdf",
        background=BackgroundTask(Path(pdf_path).unlink, missing_ok=True),
    )


@app.post("/api/demo")
def create_demo(payload: DemoRequest) -> dict:
    if payload.category not in SUPPORTED_CATEGORIES:
        raise HTTPException(status_code=422, detail="Unsupported complaint category")
    record = create_demo_reference(payload.category)
    return {
        **record,
        "escalation_steps": get_department(payload.category)["escalation_steps"],
    }


@app.post("/api/readiness")
def document_readiness(payload: ReadinessRequest) -> dict:
    department = get_department(payload.category)
    return {
        "readiness": calculate_document_readiness(
            department["required_documents"],
            payload.checked_items,
            len(department["required_documents"]),
        ),
        "priority": get_priority(payload.issue_type, payload.complaint),
    }


@app.post("/api/export/route")
def export_route(payload: RouteExportRequest) -> dict[str, str]:
    department = get_department(payload.category)
    lines = [
        "scomplain2resolve route summary",
        "",
        f"Service: {department['label']}",
        f"Responsible route: {department['authority']}",
        f"Submission guidance: {department['submission_channel']}",
        "",
        "Documents to prepare:",
        *(f"- {document}" for document in department["required_documents"]),
        "",
        "Official sources:",
        *(f"- {url}" for url in department["official_portals"]),
        "",
        "Guidance only. Nothing was submitted.",
    ]
    return {"summary": "\n".join(lines), "filename": f"{payload.category}-route-summary.txt"}


@app.post("/api/feedback")
def record_feedback(payload: FeedbackRequest) -> dict:
    key = "helpful" if payload.helpful else "not_helpful"
    FEEDBACK_COUNTS[payload.category][key] += 1
    counts = FEEDBACK_COUNTS[payload.category]
    total = counts["helpful"] + counts["not_helpful"]
    return {
        "recorded": True,
        "in_memory": True,
        "total": total,
        "helpful": counts["helpful"],
        "not_helpful": counts["not_helpful"],
    }


@app.get("/api/feedback/{category}")
def feedback_summary(category: Literal["electricity", "gas", "nadra"]) -> dict:
    counts = FEEDBACK_COUNTS[category]
    total = counts["helpful"] + counts["not_helpful"]
    return {
        "category": category,
        "total": total,
        "helpful": counts["helpful"],
        "not_helpful": counts["not_helpful"],
    }


@app.post("/api/follow-up-plan")
def follow_up_plan(payload: FollowUpRequest) -> dict:
    department = get_department(payload.category)
    start = payload.start_date or date.today()

    def add_working_days(current: date, working_days: int) -> date:
        result = current
        while working_days:
            result += timedelta(days=1)
            if result.weekday() < 5:
                working_days -= 1
        return result

    steps = [
        {
            "label": "Start",
            "date": start.isoformat(),
            "action": department["escalation_steps"][0]["action"],
        },
        {
            "label": "Suggested follow-up",
            "date": add_working_days(start, 10).isoformat(),
            "action": "Review the acknowledgement and follow up through the same official channel.",
        },
        {
            "label": "Suggested escalation review",
            "date": add_working_days(start, 20).isoformat(),
            "action": "Review the current regulator or authority escalation guidance.",
        },
    ]
    return {
        "category": payload.category,
        "planning_only": True,
        "steps": steps,
        "note": "Suggested planning dates only; not official response deadlines.",
    }




if WEB_DIST.is_dir():
    assets = WEB_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        requested = (WEB_DIST / full_path).resolve()
        if requested.is_relative_to(WEB_DIST.resolve()) and requested.is_file():
            return FileResponse(requested)
        index = WEB_DIST / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Frontend entry point not found")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
