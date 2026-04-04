"""
AI Price Suggestion Engine.

Uses historical data + Gemini to suggest fair prices.
"""
from models.schemas import PriceRequest, PriceResponse, Confidence
from services.gemini import gemini
from services.db import db
from data.mock import mock_data
import logging

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are a Nigerian service marketplace pricing assistant.
Analyze job descriptions and suggest fair prices in Nigerian Naira (₦).

Consider:
1. Job complexity from description
2. Location (Lagos/Abuja = higher prices)
3. Historical price data provided
4. Materials that might be needed

Respond in JSON:
{
  "min_price": number,
  "max_price": number,
  "median_price": number,
  "confidence": "low" | "medium" | "high",
  "reasoning": "brief explanation",
  "complexity": "simple" | "moderate" | "complex"
}"""


class PricingEngine:
    """Price suggestion logic."""
    
    async def suggest(self, request: PriceRequest) -> PriceResponse:
        """Analyze job and suggest price range."""
        
        # Get historical data
        stats = await db.get_price_stats(
            category=request.category,
            state=request.state,
            lga=request.lga
        )
        
        history = await db.get_recent_jobs(
            category=request.category,
            state=request.state,
            lga=request.lga
        )
        
        # Build prompt
        prompt = self._build_prompt(request, stats, history)
        
        try:
            # Get AI suggestion
            result = await gemini.generate_json(prompt, system=SYSTEM_PROMPT)
            
            confidence = self._get_confidence(
                result.get("confidence", "low"),
                stats.get("sample_size", 0)
            )
            
            return PriceResponse(
                success=True,
                min_price=float(result.get("min_price", 5000)),
                max_price=float(result.get("max_price", 50000)),
                median_price=float(result.get("median_price", 15000)),
                confidence=confidence,
                reasoning=result.get("reasoning", "Based on job analysis"),
                data_points=stats.get("sample_size", 0),
                is_fallback=stats.get("is_fallback", False)
            )
            
        except Exception as e:
            logger.error(f"Pricing error: {e}")
            return self._fallback(request.category, stats)
    
    def _build_prompt(
        self,
        request: PriceRequest,
        stats: dict,
        history: list
    ) -> str:
        """Build the pricing prompt."""
        prompt = f"""
Analyze this job and suggest a price:

CATEGORY: {request.category}
LOCATION: {request.lga}, {request.state}, Nigeria

JOB DESCRIPTION:
{request.description}

HISTORICAL DATA:
"""
        if stats.get("sample_size", 0) > 0:
            prompt += f"""
- Average: ₦{stats['avg']:,.0f}
- Range: ₦{stats['min']:,.0f} - ₦{stats['max']:,.0f}
- Based on {stats['sample_size']} jobs
"""
        else:
            prompt += "\n- No local data available\n"
        
        if history:
            prompt += "\nRECENT SIMILAR JOBS:\n"
            for job in history[:5]:
                if job.get("agreed_price"):
                    prompt += f"- {job.get('job_type', 'Job')}: ₦{job['agreed_price']:,}"
                    if job.get("complexity"):
                        prompt += f" ({job['complexity']})"
                    prompt += "\n"
        
        return prompt
    
    def _get_confidence(self, ai_conf: str, samples: int) -> Confidence:
        """Determine final confidence level."""
        if samples >= 20 and ai_conf == "high":
            return Confidence.HIGH
        elif samples >= 10 or ai_conf in ["medium", "high"]:
            return Confidence.MEDIUM
        return Confidence.LOW
    
    def _fallback(self, category: str, stats: dict) -> PriceResponse:
        """Fallback when AI fails."""
        
        # Use DB stats if available
        if stats.get("sample_size", 0) > 0:
            return PriceResponse(
                success=True,
                min_price=stats["min"],
                max_price=stats["max"],
                median_price=stats["median"],
                confidence=Confidence.MEDIUM,
                reasoning="Based on historical data (AI unavailable)",
                data_points=stats["sample_size"],
                is_fallback=True
            )
        
        # Use mock defaults
        defaults = mock_data.get_default_prices(category)
        
        return PriceResponse(
            success=True,
            min_price=defaults["min"],
            max_price=defaults["max"],
            median_price=defaults["median"],
            confidence=Confidence.LOW,
            reasoning=f"Default estimate for {category}",
            data_points=0,
            is_fallback=True
        )


# Singleton
pricing_engine = PricingEngine()