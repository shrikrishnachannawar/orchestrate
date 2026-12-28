import os
from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()


def _get_cipher_suite() -> Fernet:
    encryption_key = os.getenv("ENCRYPTION_KEY")
    if not encryption_key:
        raise RuntimeError(
            "ENCRYPTION_KEY is missing. Add it to your .env file before using the vault."
        )

    try:
        return Fernet(encryption_key.encode("utf-8"))
    except ValueError as exc:
        raise RuntimeError(
            "ENCRYPTION_KEY must be a valid Fernet key generated with cryptography.fernet.Fernet.generate_key()."
        ) from exc


def encrypt_api_key(raw_key: str) -> str:
    """Encrypts the user's API key before saving to the database."""
    if not raw_key or not raw_key.strip():
        raise ValueError("API key cannot be empty.")

    return _get_cipher_suite().encrypt(raw_key.encode("utf-8")).decode("utf-8")


def decrypt_api_key(encrypted_key: str) -> str:
    """Decrypts the API key in memory when an agent needs to use it."""
    if not encrypted_key or not encrypted_key.strip():
        raise ValueError("Encrypted API key cannot be empty.")

    return _get_cipher_suite().decrypt(encrypted_key.encode("utf-8")).decode("utf-8")
