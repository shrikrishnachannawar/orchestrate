"""Credential storage service. Plaintext keys never leave this module."""

from supabase import Client

from domain.models import Provider
from security import decrypt_api_key, encrypt_api_key


def save_provider_key(
    *, supabase: Client, user_id: str, provider: Provider, raw_api_key: str
) -> None:
    """Encrypt a user-owned provider key and upsert only its ciphertext."""
    if raw_api_key.strip().startswith(("sb_secret_", "sb_publishable_")):
        raise ValueError("Supabase project keys cannot be used as model provider credentials.")
    encrypted_key = encrypt_api_key(raw_api_key)
    (
        supabase.table("user_keys")
        .upsert(
            {
                "user_id": user_id,
                "provider": provider.value,
                "encrypted_key": encrypted_key,
            },
            on_conflict="user_id,provider",
        )
        .execute()
    )


def get_provider_key(*, supabase: Client, user_id: str, provider: Provider) -> str:
    """Decrypt one user-owned key for immediate in-memory provider use only."""
    response = (
        supabase.table("user_keys")
        .select("encrypted_key")
        .eq("user_id", user_id)
        .eq("provider", provider.value)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise LookupError(f"No {provider.value} credential is configured for this user.")
    return decrypt_api_key(response.data[0]["encrypted_key"])


class SupabaseProviderKeyVault:
    """Narrow credential port used by the executor for just-in-time decryption."""

    def __init__(self, supabase: Client) -> None:
        self._supabase = supabase

    def get_provider_key(self, *, user_id: str, provider: Provider) -> str:
        return get_provider_key(
            supabase=self._supabase,
            user_id=user_id,
            provider=provider,
        )
