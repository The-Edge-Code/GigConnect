"""
Fraud Detection System with Dual-Role Detection.
"""
from models.schemas import (
    FraudScoreRequest, FraudScoreResponse, FraudFlag, TransactionData
)
from services.db import db
from utils.geo import calculate_distance
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


# Score contributions
PATTERNS = {
    "gps_mismatch": {"base": 30, "severity": "high"},
    "short_completion": {"base": 25, "severity": "medium"},
    "pair_collusion": {"base": 35, "severity": "high"},
    "quick_dispute": {"base": 20, "severity": "medium"},
    "price_anomaly": {"base": 25, "severity": "medium"},
    "new_account": {"base": 20, "severity": "low"},
    "self_dealing": {"base": 100, "severity": "critical"},
    "same_device": {"base": 80, "severity": "critical"},
    "same_ip": {"base": 50, "severity": "high"},
}

# Thresholds
GPS_THRESHOLD_KM = 0.5
MIN_JOB_MINUTES = 5
MAX_PAIR_COUNT = 5
DISPUTE_WINDOW_MINUTES = 10
PRICE_DEVIATION = 3.0
NEW_ACCOUNT_HOURS = 1


class FraudEngine:
    """Fraud detection with dual-role protection."""
    
    async def score(self, request: FraudScoreRequest) -> FraudScoreResponse:
        """Score a transaction for fraud risk."""
        
        tx = request.transaction
        flags: list[FraudFlag] = []
        total = 0
        
        logger.info(f"Scoring transaction: {tx.transaction_id}")
        logger.info(f"Client user ID: {tx.client_user_id}")
        logger.info(f"Professional user ID: {tx.professional_user_id}")
        
        # ============ DUAL-ROLE CHECKS (Most Critical) ============
        
        # Check 1: Self-dealing (same user ID)
        self_dealing_flag = self._check_self_dealing(tx)
        if self_dealing_flag:
            flags.append(self_dealing_flag)
            total += self_dealing_flag.score
            logger.warning(f"SELF-DEALING DETECTED: {tx.transaction_id}")
            # Return immediately - critical fraud
            return self._build_response(tx, flags, min(100, total), auto_block=True)
        
        # Check 2: Same device
        same_device_flag = self._check_same_device(tx)
        if same_device_flag:
            flags.append(same_device_flag)
            total += same_device_flag.score
            logger.warning(f"SAME DEVICE DETECTED: {tx.transaction_id}")
        
        # Check 3: Same IP
        same_ip_flag = self._check_same_ip(tx)
        if same_ip_flag:
            flags.append(same_ip_flag)
            total += same_ip_flag.score
        
        # ============ EXISTING CHECKS ============
        
        gps_flag = self._check_gps(tx)
        if gps_flag:
            flags.append(gps_flag)
            total += gps_flag.score
        
        time_flag = self._check_time(tx)
        if time_flag:
            flags.append(time_flag)
            total += time_flag.score
        
        collusion_flag = self._check_collusion(tx)
        if collusion_flag:
            flags.append(collusion_flag)
            total += collusion_flag.score
        
        dispute_flag = self._check_dispute(tx)
        if dispute_flag:
            flags.append(dispute_flag)
            total += dispute_flag.score
        
        price_flag = await self._check_price(tx)
        if price_flag:
            flags.append(price_flag)
            total += price_flag.score
        
        account_flag = self._check_new_account(tx)
        if account_flag:
            flags.append(account_flag)
            total += account_flag.score
        
        return self._build_response(tx, flags, min(100, total))
    
    # ============ DUAL-ROLE FRAUD CHECKS ============
    
    def _check_self_dealing(self, tx: TransactionData) -> FraudFlag | None:
        """
        CRITICAL: Check if client and professional are the same user.
        """
        logger.info(f"Checking self-dealing: client_user_id={tx.client_user_id}, professional_user_id={tx.professional_user_id}")
        
        # Check user IDs
        if tx.client_user_id and tx.professional_user_id:
            if tx.client_user_id == tx.professional_user_id:
                return FraudFlag(
                    pattern="self_dealing",
                    description=f"CRITICAL: Same user account ({tx.client_user_id}) acting as both client and professional",
                    severity="critical",
                    score=PATTERNS["self_dealing"]["base"]
                )
        
        # Fallback: check if client_id equals professional_id
        if tx.client_id and tx.professional_id:
            if tx.client_id == tx.professional_id:
                return FraudFlag(
                    pattern="self_dealing",
                    description="CRITICAL: Client ID matches Professional ID",
                    severity="critical",
                    score=PATTERNS["self_dealing"]["base"]
                )
        
        return None
    
    def _check_same_device(self, tx: TransactionData) -> FraudFlag | None:
        """Check if client and professional used the same device."""
        if tx.client_device_id and tx.professional_device_id:
            if tx.client_device_id == tx.professional_device_id:
                return FraudFlag(
                    pattern="same_device",
                    description=f"Same device ID ({tx.client_device_id}) used by both parties",
                    severity="critical",
                    score=PATTERNS["same_device"]["base"]
                )
        return None
    
    def _check_same_ip(self, tx: TransactionData) -> FraudFlag | None:
        """Check if client and professional have same IP."""
        if tx.client_ip and tx.professional_ip:
            if tx.client_ip == tx.professional_ip:
                return FraudFlag(
                    pattern="same_ip",
                    description=f"Same IP address ({tx.client_ip}) used by both parties",
                    severity="high",
                    score=PATTERNS["same_ip"]["base"]
                )
        return None
    
    # ============ EXISTING CHECKS ============
    
    def _check_gps(self, tx: TransactionData) -> FraudFlag | None:
        """Check GPS mismatch."""
        if not tx.checkin_location:
            return None
        
        dist = calculate_distance(
            tx.job_location.lat, tx.job_location.lng,
            tx.checkin_location.lat, tx.checkin_location.lng
        )
        
        if dist > GPS_THRESHOLD_KM:
            severity = "critical" if dist > 2 else "high"
            score = min(50, PATTERNS["gps_mismatch"]["base"] + int(dist * 5))
            
            return FraudFlag(
                pattern="gps_mismatch",
                description=f"Check-in {dist:.2f}km from job location",
                severity=severity,
                score=score
            )
        return None
    
    def _check_time(self, tx: TransactionData) -> FraudFlag | None:
        """Check impossibly fast completion."""
        if not tx.job_created_at or not tx.job_completed_at:
            return None
        
        try:
            created = datetime.fromisoformat(tx.job_created_at.replace('Z', '+00:00'))
            completed = datetime.fromisoformat(tx.job_completed_at.replace('Z', '+00:00'))
            minutes = (completed - created).total_seconds() / 60
            
            if minutes < MIN_JOB_MINUTES:
                return FraudFlag(
                    pattern="short_completion",
                    description=f"Job completed in {minutes:.1f} minutes",
                    severity="medium",
                    score=PATTERNS["short_completion"]["base"]
                )
        except Exception as e:
            logger.warning(f"Error parsing time: {e}")
        return None
    
    def _check_collusion(self, tx: TransactionData) -> FraudFlag | None:
        """Check repeated client-professional pair."""
        if tx.pair_transaction_count > MAX_PAIR_COUNT:
            return FraudFlag(
                pattern="pair_collusion",
                description=f"Same pair has {tx.pair_transaction_count} transactions",
                severity="high",
                score=PATTERNS["pair_collusion"]["base"]
            )
        return None
    
    def _check_dispute(self, tx: TransactionData) -> FraudFlag | None:
        """Check quick dispute after payment."""
        if not tx.has_dispute or not tx.payment_released_at or not tx.dispute_filed_at:
            return None
        
        try:
            released = datetime.fromisoformat(tx.payment_released_at.replace('Z', '+00:00'))
            disputed = datetime.fromisoformat(tx.dispute_filed_at.replace('Z', '+00:00'))
            minutes = (disputed - released).total_seconds() / 60
            
            if minutes < DISPUTE_WINDOW_MINUTES:
                return FraudFlag(
                    pattern="quick_dispute",
                    description=f"Dispute filed {minutes:.1f}min after payment",
                    severity="medium",
                    score=PATTERNS["quick_dispute"]["base"]
                )
        except Exception as e:
            logger.warning(f"Error parsing dispute time: {e}")
        return None
    
    async def _check_price(self, tx: TransactionData) -> FraudFlag | None:
        """Check price anomaly."""
        stats = await db.get_price_stats(
            category=tx.category,
            state=tx.state,
            lga=tx.lga
        )
        
        if not stats.get("avg"):
            return None
        
        avg = stats["avg"]
        price = tx.agreed_price
        
        if price > avg * PRICE_DEVIATION:
            return FraudFlag(
                pattern="price_anomaly",
                description=f"Price ₦{price:,.0f} is {price/avg:.1f}x above average (₦{avg:,.0f})",
                severity="medium",
                score=PATTERNS["price_anomaly"]["base"]
            )
        
        if price < avg / PRICE_DEVIATION:
            return FraudFlag(
                pattern="price_anomaly",
                description=f"Price ₦{price:,.0f} is {avg/price:.1f}x below average",
                severity="low",
                score=15
            )
        return None
    
    def _check_new_account(self, tx: TransactionData) -> FraudFlag | None:
        """Check new account rapid activity."""
        try:
            pro_created = datetime.fromisoformat(tx.professional_created_at.replace('Z', '+00:00'))
            completed = datetime.fromisoformat(
                tx.job_completed_at.replace('Z', '+00:00')
            ) if tx.job_completed_at else datetime.now()
            
            hours = (completed - pro_created).total_seconds() / 3600
            
            if hours < NEW_ACCOUNT_HOURS:
                return FraudFlag(
                    pattern="new_account",
                    description=f"Account created {hours:.1f}h before job completed",
                    severity="low",
                    score=PATTERNS["new_account"]["base"]
                )
        except Exception as e:
            logger.warning(f"Error checking account age: {e}")
        return None
    
    def _build_response(
        self,
        tx: TransactionData,
        flags: list[FraudFlag],
        total_score: int,
        auto_block: bool = False
    ) -> FraudScoreResponse:
        """Build fraud response."""
        
        risk = self._risk_level(total_score)
        explanation = self._explain(flags, total_score)
        requires_review = total_score >= 70
        
        if auto_block or total_score >= 90:
            auto_action = "block"
        elif total_score >= 70:
            auto_action = "flag"
        else:
            auto_action = None
        
        return FraudScoreResponse(
            success=True,
            transaction_id=tx.transaction_id,
            score=total_score,
            risk_level=risk,
            flags=flags,
            explanation=explanation,
            requires_review=requires_review,
            auto_action=auto_action
        )
    
    def _risk_level(self, score: int) -> str:
        """Convert score to risk level."""
        if score >= 80:
            return "critical"
        elif score >= 60:
            return "high"
        elif score >= 40:
            return "medium"
        return "low"
    
    def _explain(self, flags: list[FraudFlag], score: int) -> str:
        """Generate plain English explanation."""
        
        if not flags:
            return "No suspicious patterns detected. Transaction appears normal."
        
        # Check for critical dual-role fraud
        for flag in flags:
            if flag.pattern == "self_dealing":
                return f"🚨 CRITICAL FRAUD: {flag.description}. This is dual-role abuse (same user as client and professional). BLOCK IMMEDIATELY."
            if flag.pattern == "same_device":
                return f"🚨 CRITICAL: {flag.description}. Strong indication of fraud or collusion."
        
        if score < 40:
            return "Minor concerns: " + "; ".join([f.description for f in flags])
        
        severity = "CRITICAL" if score >= 80 else "HIGH" if score >= 60 else "MODERATE"
        details = ". ".join([f"{f.pattern}: {f.description}" for f in flags])
        return f"{severity} RISK ({score}/100): {details}."


# Singleton
fraud_engine = FraudEngine()