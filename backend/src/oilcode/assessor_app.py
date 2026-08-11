from fastapi import FastAPI

from oilcode.assessment import assess
from oilcode.domain import AssessmentReport, AssessmentRequest

app = FastAPI(title="OilCode Assessor", version="0.1.0")


@app.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/assess", response_model=AssessmentReport)
async def assess_session(request: AssessmentRequest) -> AssessmentReport:
    return assess(request)
