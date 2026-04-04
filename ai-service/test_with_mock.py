"""
Manual testing script using mock data.
Run: python test_with_mock.py
"""
import asyncio
from data.mock import mock_data
from models.schemas import (
    MatchRequest, JobInfo, Location,
    PriceRequest,
    DisputeChatRequest, DisputeContext, DisputeType,
    FraudScoreRequest, TransactionData
)
from matching import matching_engine
from pricing import pricing_engine
from dispute import dispute_engine
from fraud import fraud_engine
from datetime import datetime, timedelta


def print_header(title: str):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


async def test_matching():
    """Test professional matching with mock data."""
    print_header("TESTING: Professional Matching")
    
    # Get mock professionals
    professionals = mock_data.get_professionals(available_only=True)
    print(f"\nAvailable professionals: {len(professionals)}")
    for p in professionals:
        print(f"  - {p.name} ({p.average_rating}★) - {p.similar_jobs} similar jobs")
    
    # Create a job request
    request = MatchRequest(
        job=JobInfo(
            job_id="test-job-001",
            category_id="cat-plumbing",
            category_name="Plumbing",
            title="Fix leaking kitchen sink",
            description="Water is dripping from the pipe under my kitchen sink",
            urgency="medium"
        ),
        client_location=Location(lat=6.5244, lng=3.3792),  # Lagos Island
        professionals=professionals,
        radius_km=15
    )
    
    # Run matching
    result = await matching_engine.match(request)
    
    print(f"\n✅ Match Result:")
    print(f"   Job ID: {result.job_id}")
    print(f"   Radius: {result.radius_km}km (expanded: {result.radius_expanded})")
    print(f"   Message: {result.message}")
    print(f"\n   Ranked Professionals:")
    for i, pro in enumerate(result.professionals, 1):
        print(f"   {i}. {pro.name}")
        print(f"      Score: {pro.score}/100")
        print(f"      Distance: {pro.distance_km}km")
        print(f"      Rating: {pro.rating}★")
        print(f"      Reasons: {', '.join(pro.reasons)}")
        print()


async def test_pricing():
    """Test price suggestion with mock data."""
    print_header("TESTING: Price Suggestion")
    
    # Show default prices
    print("\nDefault price ranges:")
    for category in ["Plumbing", "Electrical", "Carpentry", "Cleaning"]:
        prices = mock_data.get_default_prices(category)
        print(f"  {category}: ₦{prices['min']:,} - ₦{prices['max']:,} (median: ₦{prices['median']:,})")
    
    # Test price suggestion
    request = PriceRequest(
        description="I have a leaking pipe under my kitchen sink. The water drips constantly and has been going on for two days.",
        category="Plumbing",
        location=Location(lat=6.5244, lng=3.3792),
        state="Lagos",
        lga="Ikeja"
    )
    
    result = await pricing_engine.suggest(request)
    
    print(f"\n✅ Price Suggestion Result:")
    print(f"   Min: ₦{result.min_price:,.0f}")
    print(f"   Max: ₦{result.max_price:,.0f}")
    print(f"   Median: ₦{result.median_price:,.0f}")
    print(f"   Confidence: {result.confidence}")
    print(f"   Reasoning: {result.reasoning}")
    print(f"   Data points: {result.data_points}")
    print(f"   Is fallback: {result.is_fallback}")


async def test_dispute_auto_resolve():
    """Test dispute auto-resolution (no-show case)."""
    print_header("TESTING: Dispute Auto-Resolution (No-Show)")
    
    # Create a no-show dispute (professional never checked in)
    context = DisputeContext(
        dispute_id="disp-test-001",
        job_id="job-test-001",
        job_title="Fix kitchen plumbing",
        job_description="Leaking pipe",
        job_category="Plumbing",
        agreed_price=15000,
        client_id="client-001",
        professional_id="pro-001",
        client_checkin=None,
        professional_checkin=None,  # Professional never checked in!
        job_status="accepted",
        dispute_type=DisputeType.NO_SHOW,
        dispute_description="The plumber never showed up"
    )
    
    request = DisputeChatRequest(
        dispute_id="disp-test-001",
        context=context,
        message="I've been waiting for 2 hours and the plumber never came!",
        sender_id="client-001",
        sender_type="client"
    )
    
    result = await dispute_engine.chat(request)
    
    print(f"\n✅ Dispute Chat Result:")
    print(f"   Reply: {result.reply}")
    print(f"   Action: {result.action}")
    print(f"   Can auto-resolve: {result.can_auto_resolve}")
    if result.resolution:
        print(f"   Resolution: {result.resolution.type}")
        print(f"   Reason: {result.resolution.reason}")


async def test_dispute_conversation():
    """Test dispute conversation (needs investigation)."""
    print_header("TESTING: Dispute Conversation (Poor Quality)")
    
    # Create a poor quality dispute (both checked in, so not auto-resolvable)
    context = DisputeContext(
        dispute_id="disp-test-002",
        job_id="job-test-002",
        job_title="Electrical installation",
        job_description="Install 4 new power outlets",
        job_category="Electrical",
        agreed_price=25000,
        client_id="client-002",
        professional_id="pro-002",
        client_checkin="2024-01-15T10:00:00Z",
        professional_checkin="2024-01-15T10:05:00Z",
        job_status="completed",
        dispute_type=DisputeType.POOR_QUALITY,
        dispute_description="The outlets installed don't work properly"
    )
    
    request = DisputeChatRequest(
        dispute_id="disp-test-002",
        context=context,
        message="Two of the outlets he installed don't work at all, and one sparks when I plug something in!",
        sender_id="client-002",
        sender_type="client"
    )
    
    result = await dispute_engine.chat(request)
    
    print(f"\n✅ Dispute Chat Result:")
    print(f"   Reply: {result.reply}")
    print(f"   Action: {result.action}")
    print(f"   Quick replies: {result.quick_replies}")
    print(f"   Needs escalation: {result.needs_escalation}")


async def test_fraud_clean():
    """Test fraud detection with a clean transaction."""
    print_header("TESTING: Fraud Detection (Clean Transaction)")
    
    now = datetime.now()
    
    transaction = TransactionData(
        transaction_id="tx-clean-001",
        job_id="job-001",
        client_id="client-001",
        professional_id="pro-001",
        job_location=Location(lat=6.5244, lng=3.3792),
        checkin_location=Location(lat=6.5245, lng=3.3793),  # Very close - legitimate
        job_created_at=(now - timedelta(hours=2)).isoformat(),
        job_completed_at=now.isoformat(),
        checkin_at=(now - timedelta(hours=1, minutes=30)).isoformat(),
        agreed_price=15000,
        category="Plumbing",
        state="Lagos",
        lga="Ikeja",
        client_created_at=(now - timedelta(days=60)).isoformat(),  # Old account
        professional_created_at=(now - timedelta(days=180)).isoformat(),  # Old account
        pair_transaction_count=2  # Normal
    )
    
    request = FraudScoreRequest(transaction=transaction)
    result = await fraud_engine.score(request)
    
    print(f"\n✅ Fraud Score Result:")
    print(f"   Score: {result.score}/100")
    print(f"   Risk Level: {result.risk_level}")
    print(f"   Requires Review: {result.requires_review}")
    print(f"   Flags: {len(result.flags)}")
    print(f"   Explanation: {result.explanation}")


async def test_fraud_suspicious():
    """Test fraud detection with a suspicious transaction."""
    print_header("TESTING: Fraud Detection (Suspicious Transaction)")
    
    now = datetime.now()
    
    transaction = TransactionData(
        transaction_id="tx-sus-001",
        job_id="job-002",
        client_id="client-002",
        professional_id="pro-002",
        job_location=Location(lat=6.5244, lng=3.3792),  # Lagos Island
        checkin_location=Location(lat=6.6500, lng=3.5000),  # 15km away! Suspicious
        job_created_at=(now - timedelta(minutes=3)).isoformat(),
        job_completed_at=now.isoformat(),  # Only 3 minutes! Suspicious
        checkin_at=(now - timedelta(minutes=2)).isoformat(),
        agreed_price=500000,  # ₦500k for plumbing? Suspicious
        category="Plumbing",
        state="Lagos",
        lga="Ikeja",
        client_created_at=(now - timedelta(minutes=30)).isoformat(),  # Brand new account
        professional_created_at=(now - timedelta(minutes=45)).isoformat(),  # Brand new
        pair_transaction_count=8  # Same pair 8 times? Collusion?
    )
    
    request = FraudScoreRequest(transaction=transaction)
    result = await fraud_engine.score(request)
    
    print(f"\n✅ Fraud Score Result:")
    print(f"   Score: {result.score}/100")
    print(f"   Risk Level: {result.risk_level}")
    print(f"   Requires Review: {result.requires_review}")
    print(f"   Auto Action: {result.auto_action}")
    print(f"\n   Flags detected:")
    for flag in result.flags:
        print(f"   - {flag.pattern}: {flag.description} (severity: {flag.severity}, +{flag.score} points)")
    print(f"\n   Explanation: {result.explanation}")


async def run_all_tests():
    """Run all mock data tests."""
    print("\n" + "🧪" * 30)
    print("     PROCONNECT AI SERVICE - MOCK DATA TESTS")
    print("🧪" * 30)
    
    await test_matching()
    await test_pricing()
    await test_dispute_auto_resolve()
    await test_dispute_conversation()
    await test_fraud_clean()
    await test_fraud_suspicious()
    
    print("\n" + "=" * 60)
    print("  ✅ ALL MOCK TESTS COMPLETED!")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(run_all_tests())