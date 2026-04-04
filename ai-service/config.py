from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    # AI
    gemini_api_key: str
    
    # Database
    supabase_url: str
    supabase_key: str
    
    # Service
    port: int = 8001
    environment: str = "development"
    
    # Matching
    default_radius_km: float = 10.0
    max_radius_km: float = 50.0
    min_professionals: int = 3
    
    # Fraud
    fraud_threshold: int = 70
    
    # New Pydantic v2 way
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()