"""Application configuration loaded from the environment.

Secrets deliberately stay out of this module's public representation so they
cannot accidentally be placed in logs or API responses.
"""

import os
from dataclasses import dataclass, field
from typing import Optional

from cryptography.fernet import Fernet
from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    supabase_url: Optional[str]
    supabase_service_role_key: Optional[str] = field(repr=False)
    encryption_key: Optional[str] = field(repr=False)

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def encryption_configured(self) -> bool:
        if not self.encryption_key:
            return False
        try:
            Fernet(self.encryption_key.encode("utf-8"))
        except ValueError:
            return False
        return True


def get_settings() -> Settings:
    """Return the current process configuration without exposing it in logs."""
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        encryption_key=os.getenv("ENCRYPTION_KEY"),
    )
