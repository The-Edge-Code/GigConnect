# GIGCONNECT AI Service

AI-powered microservice for the ProConnect marketplace.

## Features

- **Smart Matching** - Ranks professionals by distance, rating, experience
- **Price Suggestion** - AI-powered fair price estimates
- **Dispute Chatbot** - Automated dispute resolution
- **Fraud Detection** - Transaction risk scoring

## Quick Start

```bash
# Clone
git clone <repo>
cd gig-connect

# Setup
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Add your GEMINI_API_KEY and SUPABASE credentials

# Run
python main.py