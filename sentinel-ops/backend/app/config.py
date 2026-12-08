from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config= SettingsConfigDict(env_file=".env", extra="ignore")
    database_url:str
    redis_url:str

    openai_api_key:str=""
    anthropic_api_key:str=""
    gemini_api_key:str=""

    # Which company answers for each agent: openai, anthropic, or gemini.
    triage_llm_provider: str = "openai"
    diagnosis_llm_provider: str = "openai"
    remediation_llm_provider: str = "openai"
    customer_impact_llm_provider: str = "openai"
    postmortem_llm_provider: str = "openai"

    openai_model: str = "gpt-4.1-mini"
    anthropic_model: str = "claude-haiku-5-5"
    gemini_model: str = "gemini-3.8-flash"

    cloudwatch_webhook_secret: str = ""
    datadog_webhook_secret: str = ""
    slack_bot_token: str = ""

    hubspot_client_id: str = ""
    hubspot_client_secret: str = ""
    hubspot_redirect_uri: str = "http://localhost:8010/oauth/hubspot/callback"

settings=Settings()