from fastapi import FastAPI

from oilcode.domain import SimulationStepRequest, SimulationStepResponse
from oilcode.simulation import simulate_step

app = FastAPI(title="OilCode Sim Engine", version="0.1.0")


@app.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/step", response_model=SimulationStepResponse)
async def step(request: SimulationStepRequest) -> SimulationStepResponse:
    return simulate_step(request)
