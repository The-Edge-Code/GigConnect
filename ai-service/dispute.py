"""
AI Dispute Resolution Chatbot.
"""
from models.schemas import (
    DisputeChatRequest, DisputeChatResponse, DisputeSummarizeRequest,
    DisputeSummary, DisputeType, SuggestedAction, Resolution,
    ResolutionType, Confidence
)
from services.gemini import gemini
import logging
import traceback

logger = logging.getLogger(__name__)


CHAT_SYSTEM = """You are a dispute resolution assistant for ProConnect, a Nigerian service marketplace.

YOUR ROLE:
- Collect information fairly from both parties
- Ask clarifying questions
- Stay neutral and professional
- Suggest fair resolutions when ready

ACTIONS YOU CAN TAKE:
- none: Continue conversation
- request_evidence: Ask for photos/proof
- suggest_resolution: Propose a solution
- escalate: Send to human moderator
- auto_resolve: Clear-cut case

RESOLUTION TYPES (use exactly these values):
- full_refund: Client gets all money back
- partial_refund: Client gets some back
- release_payment: Professional gets paid
- redo_work: Professional fixes issue
- no_action: No changes

Respond in JSON:
{
  "reply": "your message",
  "action": "none|request_evidence|suggest_resolution|escalate|auto_resolve",
  "resolution": {"type": "full_refund|partial_refund|release_payment|redo_work|no_action", "amount": number|null, "reason": "..."} (if suggesting),
  "quick_replies": ["option1", "option2"],
  "needs_escalation": boolean,
  "can_auto_resolve": boolean
}"""


SUMMARY_SYSTEM = """You are a dispute summarizer for moderators.

Create a clear summary with:
1. What happened
2. Claims from both sides
3. Evidence provided
4. Your recommendation

IMPORTANT: For resolution type, use EXACTLY one of:
- full_refund
- partial_refund
- release_payment
- redo_work
- no_action

Respond ONLY with valid JSON:
{
  "summary": "2-3 sentences",
  "key_facts": ["fact1", "fact2"],
  "client_claims": ["claim1"],
  "professional_claims": ["claim1"],
  "evidence": ["evidence1"],
  "recommended_resolution": {"type": "full_refund|partial_refund|release_payment|redo_work|no_action", "amount": null, "reason": "..."},
  "confidence": "low|medium|high",
  "auto_resolvable": false,
  "auto_resolve_reason": null
}"""


def format_price(price: float | None) -> str:
    """Format price as Naira or N/A."""
    if price is None:
        return "N/A"
    return f"₦{price:,.0f}"


def normalize_resolution_type(raw_type: str) -> str:
    """
    Normalize AI-generated resolution type to valid enum value.
    Handles variations like 'Refund', 'FULL_REFUND', 'refund', etc.
    """
    if not raw_type:
        return "no_action"
    
    raw_lower = raw_type.lower().strip().replace(" ", "_").replace("-", "_")
    
    # Map common variations to valid enum values
    mappings = {
        # Full refund variations
        "refund": "full_refund",
        "full_refund": "full_refund",
        "fullrefund": "full_refund",
        "complete_refund": "full_refund",
        "total_refund": "full_refund",
        
        # Partial refund variations
        "partial_refund": "partial_refund",
        "partialrefund": "partial_refund",
        "partial": "partial_refund",
        "half_refund": "partial_refund",
        
        # Release payment variations
        "release_payment": "release_payment",
        "releasepayment": "release_payment",
        "release": "release_payment",
        "pay_professional": "release_payment",
        "pay": "release_payment",
        
        # Redo work variations
        "redo_work": "redo_work",
        "redowork": "redo_work",
        "redo": "redo_work",
        "fix": "redo_work",
        "repair": "redo_work",
        "retry": "redo_work",
        
        # No action variations
        "no_action": "no_action",
        "noaction": "no_action",
        "none": "no_action",
        "dismiss": "no_action",
        "rejected": "no_action",
    }
    
    return mappings.get(raw_lower, "no_action")


def normalize_confidence(raw_confidence: str) -> str:
    """Normalize confidence level."""
    if not raw_confidence:
        return "low"
    
    raw_lower = raw_confidence.lower().strip()
    
    if raw_lower in ["high", "confident", "very_confident"]:
        return "high"
    elif raw_lower in ["medium", "moderate", "mid"]:
        return "medium"
    else:
        return "low"


def normalize_action(raw_action: str) -> str:
    """Normalize suggested action."""
    if not raw_action:
        return "none"
    
    raw_lower = raw_action.lower().strip().replace(" ", "_").replace("-", "_")
    
    valid_actions = ["none", "request_evidence", "suggest_resolution", "escalate", "auto_resolve"]
    
    if raw_lower in valid_actions:
        return raw_lower
    
    # Map variations
    if "evidence" in raw_lower or "photo" in raw_lower or "proof" in raw_lower:
        return "request_evidence"
    if "suggest" in raw_lower or "resolution" in raw_lower or "resolve" in raw_lower:
        return "suggest_resolution"
    if "escalate" in raw_lower or "human" in raw_lower or "manual" in raw_lower:
        return "escalate"
    if "auto" in raw_lower:
        return "auto_resolve"
    
    return "none"


class DisputeEngine:
    """Dispute resolution logic."""
    
    async def chat(self, request: DisputeChatRequest) -> DisputeChatResponse:
        """Handle one turn of dispute conversation."""
        
        # Check auto-resolve cases
        auto = self._check_auto_resolve(request)
        if auto:
            return auto
        
        prompt = self._build_chat_prompt(request)
        
        try:
            result = await gemini.generate_json(prompt, system=CHAT_SYSTEM)
            
            resolution = None
            if result.get("resolution"):
                r = result["resolution"]
                resolution = Resolution(
                    type=ResolutionType(normalize_resolution_type(r.get("type", "no_action"))),
                    amount=r.get("amount"),
                    reason=r.get("reason", "")
                )
            
            return DisputeChatResponse(
                success=True,
                dispute_id=request.dispute_id,
                reply=result.get("reply", "Could you tell me more?"),
                action=SuggestedAction(normalize_action(result.get("action", "none"))),
                resolution=resolution,
                quick_replies=result.get("quick_replies", [])[:3],
                needs_escalation=result.get("needs_escalation", False),
                can_auto_resolve=result.get("can_auto_resolve", False)
            )
            
        except Exception as e:
            logger.error(f"Dispute chat error: {e}")
            logger.error(traceback.format_exc())
            return DisputeChatResponse(
                success=True,
                dispute_id=request.dispute_id,
                reply="I'm having trouble understanding. Could you rephrase that?",
                action=SuggestedAction.NONE,
                quick_replies=["Start over", "Talk to human"]
            )
    
    async def summarize(self, request: DisputeSummarizeRequest) -> DisputeSummary:
        """Generate dispute summary for moderators."""
        
        prompt = self._build_summary_prompt(request)
        
        logger.info(f"Generating summary for dispute: {request.dispute_id}")
        
        try:
            result = await gemini.generate_json(prompt, system=SUMMARY_SYSTEM)
            
            logger.info(f"Raw AI result: {result}")
            
            # Parse recommended resolution with normalization
            rec = result.get("recommended_resolution", {})
            raw_type = rec.get("type", "no_action")
            normalized_type = normalize_resolution_type(raw_type)
            
            logger.info(f"Resolution type: '{raw_type}' -> '{normalized_type}'")
            
            resolution = Resolution(
                type=ResolutionType(normalized_type),
                amount=rec.get("amount"),
                reason=rec.get("reason", "")
            )
            
            # Normalize confidence
            raw_confidence = result.get("confidence", "low")
            normalized_confidence = normalize_confidence(raw_confidence)
            
            return DisputeSummary(
                success=True,
                dispute_id=request.dispute_id,
                summary=result.get("summary", "Summary unavailable"),
                key_facts=result.get("key_facts", []),
                client_claims=result.get("client_claims", []),
                professional_claims=result.get("professional_claims", []),
                evidence=result.get("evidence", []),
                recommended_resolution=resolution,
                confidence=Confidence(normalized_confidence),
                auto_resolvable=result.get("auto_resolvable", False),
                auto_resolve_reason=result.get("auto_resolve_reason")
            )
            
        except Exception as e:
            logger.error(f"Summary error: {e}")
            logger.error(traceback.format_exc())
            
            return DisputeSummary(
                success=False,
                dispute_id=request.dispute_id,
                summary=f"Error generating summary: {str(e)[:100]}",
                key_facts=[],
                client_claims=[],
                professional_claims=[],
                evidence=[],
                recommended_resolution=Resolution(
                    type=ResolutionType.NO_ACTION,
                    reason="Manual review required due to AI error"
                ),
                confidence=Confidence.LOW,
                auto_resolvable=False
            )
    
    def _check_auto_resolve(self, request: DisputeChatRequest) -> DisputeChatResponse | None:
        """Check for auto-resolvable cases."""
        ctx = request.context
        
        # No-show with no GPS check-in
        if ctx.dispute_type == DisputeType.NO_SHOW and not ctx.professional_checkin:
            return DisputeChatResponse(
                success=True,
                dispute_id=request.dispute_id,
                reply="I can see the professional never checked in at your location. "
                      "This qualifies for an automatic full refund. "
                      "Your refund will be processed within 24-48 hours.",
                action=SuggestedAction.AUTO_RESOLVE,
                resolution=Resolution(
                    type=ResolutionType.FULL_REFUND,
                    reason="Professional GPS never matched job location"
                ),
                can_auto_resolve=True
            )
        
        return None
    
    def _build_chat_prompt(self, request: DisputeChatRequest) -> str:
        """Build chat prompt."""
        ctx = request.context
        
        prompt = f"""
DISPUTE INFO:
- ID: {ctx.dispute_id}
- Type: {ctx.dispute_type.value}
- Description: {ctx.dispute_description}

JOB INFO:
- Title: {ctx.job_title}
- Category: {ctx.job_category}
- Agreed Price: {format_price(ctx.agreed_price)}
- Status: {ctx.job_status}
- Professional checked in: {"Yes" if ctx.professional_checkin else "No"}
- Client confirmed: {"Yes" if ctx.client_checkin else "No"}

SPEAKER: {request.sender_type.upper()}

CONVERSATION:
"""
        for msg in request.history[-10:]:
            prompt += f"{msg.role.upper()}: {msg.content}\n"
        
        prompt += f"\n{request.sender_type.upper()}: {request.message}\n"
        prompt += "\nRespond as the dispute assistant:"
        
        return prompt
    
    def _build_summary_prompt(self, request: DisputeSummarizeRequest) -> str:
        """Build summary prompt."""
        ctx = request.context
        
        prompt = f"""
Summarize this dispute for a moderator:

DISPUTE:
- ID: {ctx.dispute_id}
- Type: {ctx.dispute_type.value}
- Description: {ctx.dispute_description}

JOB:
- Title: {ctx.job_title}
- Category: {ctx.job_category}
- Agreed Price: {format_price(ctx.agreed_price)}
- Final Price: {format_price(ctx.final_price)}
- Job Status: {ctx.job_status}
- Professional checked in: {"Yes at " + ctx.professional_checkin if ctx.professional_checkin else "NO"}
- Client confirmed: {"Yes at " + ctx.client_checkin if ctx.client_checkin else "NO"}

CONVERSATION HISTORY:
"""
        if request.history:
            for msg in request.history:
                sender = msg.sender_type.upper() if msg.sender_type else msg.role.upper()
                prompt += f"[{sender}]: {msg.content}\n"
        else:
            prompt += "(No conversation history)\n"
        
        prompt += """

IMPORTANT: For "type" in recommended_resolution, use EXACTLY one of:
full_refund, partial_refund, release_payment, redo_work, no_action

Generate the summary JSON:
"""
        
        return prompt


# Singleton
dispute_engine = DisputeEngine()