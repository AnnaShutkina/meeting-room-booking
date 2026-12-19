from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_file=".env",extra="ignore")
    database_url:str="postgresql+asyncpg://booking:booking@localhost:5432/booking"
    secret_key:str="development-only-change-me"
    calendar_base_url:str="http://localhost:9000"
    api_prefix:str="/api/v1"
settings=Settings()
