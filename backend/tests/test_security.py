import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from security import decrypt_api_key, encrypt_api_key


class FernetSecurityTests(unittest.TestCase):
    def test_encrypts_and_decrypts_a_provider_key(self) -> None:
        key = Fernet.generate_key().decode("utf-8")
        with patch.dict(os.environ, {"ENCRYPTION_KEY": key}):
            encrypted = encrypt_api_key("provider-secret")
            self.assertNotEqual(encrypted, "provider-secret")
            self.assertEqual(decrypt_api_key(encrypted), "provider-secret")

    def test_rejects_an_invalid_fernet_key(self) -> None:
        with patch.dict(os.environ, {"ENCRYPTION_KEY": "not-a-fernet-key"}):
            with self.assertRaises(RuntimeError):
                encrypt_api_key("provider-secret")
