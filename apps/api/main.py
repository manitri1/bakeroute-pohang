"""BakeRoute Pohang FastAPI application entrypoint.

Phase 1 scope: tourist route recommendation agent (SPEC-ROUTE-001),
multilingual route copy agent (SPEC-LOCALE-001), and merchant multilingual
content generation agent (SPEC-MERCHANT-001).
"""

from fastapi import FastAPI

from routers import localize, merchant, routes

app = FastAPI(
    title="BakeRoute Pohang API",
    description="Tourist route recommendation and localization API for Pohang.",
    version="0.1.0",
)

app.include_router(routes.router)
app.include_router(localize.router)
app.include_router(merchant.router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Health check endpoint used by deployment platforms (Railway) and CI."""
    return {"status": "ok"}
