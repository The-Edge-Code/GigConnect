"""
Professional Matching - Ranks professionals for a job.
With dual-role protection: Users cannot match with themselves.
"""
from models.schemas import (
    MatchRequest, MatchResponse, RankedProfessional, Professional, Location
)
from utils.geo import calculate_distance
from config import get_settings
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


class MatchingEngine:
    """Professional matching logic with self-match prevention."""
    
    # Weights
    W_DISTANCE = 0.40
    W_RATING = 0.25
    W_SIMILAR = 0.20
    W_RESPONSE = 0.15
    
    def __init__(self):
        self.default_radius = settings.default_radius_km
        self.max_radius = settings.max_radius_km
        self.min_pros = settings.min_professionals
    
    async def match(self, request: MatchRequest) -> MatchResponse:
        """Score and rank professionals for a job."""
        
        radius = request.radius_km or self.default_radius
        expanded = False
        
        # Get client user ID for self-match prevention
        client_user_id = getattr(request, 'client_user_id', None)
        
        # Filter available + in radius + NOT THE SAME USER
        candidates = self._filter(
            request.professionals,
            request.client_location,
            radius,
            exclude_user_id=client_user_id
        )
        
        # Expand radius if needed
        while len(candidates) < self.min_pros and radius < self.max_radius:
            radius = min(radius * 1.5, self.max_radius)
            expanded = True
            candidates = self._filter(
                request.professionals,
                request.client_location,
                radius,
                exclude_user_id=client_user_id
            )
        
        # Score each candidate
        scored = []
        for pro in candidates:
            dist = calculate_distance(
                request.client_location.lat,
                request.client_location.lng,
                pro.location.lat,
                pro.location.lng
            )
            score, reasons = self._score(pro, dist, radius, request.job.urgency)
            scored.append({
                "pro": pro,
                "score": score,
                "dist": dist,
                "reasons": reasons
            })
        
        # Sort by score descending
        scored.sort(key=lambda x: x["score"], reverse=True)
        
        # Take top 10
        top = scored[:10]
        
        # Build response
        ranked = [
            RankedProfessional(
                id=c["pro"].id,
                name=c["pro"].name,
                score=round(c["score"], 1),
                distance_km=round(c["dist"], 2),
                rating=c["pro"].average_rating,
                similar_jobs=c["pro"].similar_jobs,
                reasons=c["reasons"]
            )
            for c in top
        ]
        
        msg = self._message(len(ranked), expanded, radius)
        
        return MatchResponse(
            success=True,
            job_id=request.job.job_id,
            professionals=ranked,
            radius_km=radius,
            radius_expanded=expanded,
            message=msg
        )
    
    def _filter(
        self,
        professionals: list[Professional],
        client_loc: Location,
        radius: float,
        exclude_user_id: str = None
    ) -> list[Professional]:
        """
        Filter by availability, distance, and EXCLUDE SELF.
        
        This prevents dual-role users from seeing themselves.
        """
        result = []
        
        for pro in professionals:
            # Skip unavailable
            if not pro.is_available:
                continue
            
            # CRITICAL: Skip if this is the same user (dual-role prevention)
            if exclude_user_id:
                # Check if professional has a user_id field
                pro_user_id = getattr(pro, 'user_id', None) or pro.id
                if pro_user_id == exclude_user_id:
                    logger.info(f"Excluding professional {pro.id} - same as client user {exclude_user_id}")
                    continue
            
            # Check distance
            dist = calculate_distance(
                client_loc.lat, client_loc.lng,
                pro.location.lat, pro.location.lng
            )
            if dist <= radius:
                result.append(pro)
        
        return result
    
    def _score(
        self,
        pro: Professional,
        distance: float,
        max_dist: float,
        urgency: str
    ) -> tuple[float, list[str]]:
        """Calculate match score."""
        reasons = []
        
        # Adjust weights for urgent jobs
        if urgency in ["high", "emergency"]:
            w_dist, w_rate, w_sim, w_resp = 0.50, 0.20, 0.15, 0.15
        else:
            w_dist = self.W_DISTANCE
            w_rate = self.W_RATING
            w_sim = self.W_SIMILAR
            w_resp = self.W_RESPONSE
        
        # Distance score (closer = better)
        dist_score = max(0, 100 - (distance / max_dist * 100))
        
        # Rating score (0-5 → 0-100)
        rate_score = (pro.average_rating / 5) * 100
        
        # Similar jobs score (cap at 50)
        sim_score = min(100, (pro.similar_jobs / 50) * 100)
        
        # Response rate score
        resp_score = pro.response_rate * 100
        
        # Total
        total = (
            dist_score * w_dist +
            rate_score * w_rate +
            sim_score * w_sim +
            resp_score * w_resp
        )
        
        # Generate reasons
        if distance <= 2:
            reasons.append(f"Very close ({distance:.1f}km)")
        elif distance <= 5:
            reasons.append(f"Nearby ({distance:.1f}km)")
        
        if pro.average_rating >= 4.5:
            reasons.append(f"Top rated ({pro.average_rating}★)")
        elif pro.average_rating >= 4.0:
            reasons.append(f"Highly rated ({pro.average_rating}★)")
        
        if pro.similar_jobs >= 20:
            reasons.append(f"Very experienced ({pro.similar_jobs} similar jobs)")
        elif pro.similar_jobs >= 10:
            reasons.append(f"Experienced ({pro.similar_jobs} similar jobs)")
        
        if pro.response_rate >= 0.9:
            reasons.append("Very responsive")
        
        return total, reasons
    
    def _message(self, count: int, expanded: bool, radius: float) -> str:
        """Generate result message."""
        if count == 0:
            return f"No professionals available within {radius:.0f}km"
        
        msg = f"Found {count} professional{'s' if count > 1 else ''}"
        if expanded:
            msg += f" (expanded to {radius:.0f}km)"
        return msg


# Singleton
matching_engine = MatchingEngine()