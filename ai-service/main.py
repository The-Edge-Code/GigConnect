"""
GiG-Connect AI Service - FastAPI Entry Point

Endpoints:
- POST /ai/match           → Professional matching
- POST /ai/price-suggest   → Price suggestion
- POST /ai/dispute/chat    → Dispute chatbot
- POST /ai/dispute/summarize → Dispute summary
- POST /ai/fraud/score     → Fraud detection
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging
import time

from config import get_settings
from models.schemas import (
    MatchRequest, MatchResponse,
    PriceRequest, PriceResponse,
    DisputeChatRequest, DisputeChatResponse,
    DisputeSummarizeRequest, DisputeSummary,
    FraudScoreRequest, FraudScoreResponse,
    ErrorResponse
)
from matching import matching_engine
from pricing import pricing_engine
from dispute import dispute_engine
from fraud import fraud_engine

# Setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 GiG-Connect AI Service starting...")
    logger.info(f"Environment: {settings.environment}")
    yield
    logger.info("👋 Shutting down...")


# Create app
app = FastAPI(
    title="GiG-Connect AI Service",
    description="AI-powered features for the GiG-Connect marketplace",
    version="1.0.0",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================== MIDDLEWARE ====================

@app.middleware("http")
async def log_requests(request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start
    logger.info(f"{request.method} {request.url.path} - {response.status_code} - {duration:.3f}s")
    return response


# ==================== HEALTH ====================

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "proconnect-ai"}


@app.get("/")
async def root():
    return {
        "service": "ProConnect AI",
        "version": "1.0.0",
        "endpoints": [
            "POST /ai/match",
            "POST /ai/price-suggest",
            "POST /ai/dispute/chat",
            "POST /ai/dispute/summarize",
            "POST /ai/fraud/score"
        ]
    }


# ==================== AI ENDPOINTS ====================

@app.post("/ai/match", response_model=MatchResponse)
async def match_professionals(request: MatchRequest):
    """
    Match professionals to a job.
    
    Returns ranked list of up to 10 professionals based on:
    - Distance (40%)
    - Rating (25%)
    - Experience (20%)
    - Response rate (15%)
    """
    try:
        return await matching_engine.match(request)
    except Exception as e:
        logger.error(f"Match error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ai/price-suggest", response_model=PriceResponse)
async def suggest_price(request: PriceRequest):
    """
    Suggest price range for a job.
    
    Uses historical data + AI to estimate fair prices.
    Returns min, max, median with confidence level.
    """
    try:
        return await pricing_engine.suggest(request)
    except Exception as e:
        logger.error(f"Price error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ai/dispute/chat", response_model=DisputeChatResponse)
async def dispute_chat(request: DisputeChatRequest):
    """
    Handle one turn of dispute conversation.
    
    Auto-resolves clear cases (e.g., no GPS check-in).
    Suggests resolutions or escalates when needed.
    """
    try:
        return await dispute_engine.chat(request)
    except Exception as e:
        logger.error(f"Dispute chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ai/dispute/summarize", response_model=DisputeSummary)
async def dispute_summarize(request: DisputeSummarizeRequest):
    """
    Generate dispute summary for moderators.
    
    Creates structured summary with:
    - Key facts
    - Claims from both parties
    - Evidence
    - Recommended resolution
    """
    try:
        return await dispute_engine.summarize(request)
    except Exception as e:
        logger.error(f"Summary error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ai/fraud/score", response_model=FraudScoreResponse)
async def fraud_score(request: FraudScoreRequest):
    """
    Score transaction for fraud risk.
    
    Checks for:
    - GPS mismatch
    - Impossible completion time
    - Collusion patterns
    - Price anomalies
    - New account rush
    
    Returns score 0-100 with explanation.
    """
    try:
        return await fraud_engine.score(request)
    except Exception as e:
        logger.error(f"Fraud error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== RUN ====================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.environment == "development"
    )