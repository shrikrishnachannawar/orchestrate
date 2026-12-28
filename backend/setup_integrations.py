"""Local, interactive onboarding for the personal Supabase/Gemini workspace.

Never pass credentials as command-line arguments. A Gemini key is stored in the
user's encrypted vault only. This utility never calls the Gemini API.
"""

import argparse
from getpass import getpass
from pathlib import Path
import sys
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from dotenv import dotenv_values, set_key
from fastapi.security import HTTPAuthorizationCredentials
from supabase import create_client
from supabase.lib.client_options import ClientOptions
from supabase_auth.errors import AuthApiError

from auth import get_current_user_id
from domain.models import Provider
from services.vault import save_provider_key


ENV_PATH = Path(__file__).with_name(".env")


def encryption_valid(value: str | None) -> bool:
    if not value:
        return False
    try:
        Fernet(value.encode("utf-8"))
        return True
    except ValueError:
        return False


def initialize_encryption() -> None:
    config = dotenv_values(ENV_PATH)
    previous = config.get("ENCRYPTION_KEY")
    if encryption_valid(previous):
        print("A valid Fernet key is already configured; kept existing key.")
        return
    # Earlier versions placed a publishable Supabase key in this field.
    if previous and previous.startswith("sb_publishable_") and not config.get("SUPABASE_PUBLISHABLE_KEY"):
        set_key(str(ENV_PATH), "SUPABASE_PUBLISHABLE_KEY", previous)
    set_key(str(ENV_PATH), "ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    print("Generated and stored valid Fernet encryption key locally.")


def configure_supabase() -> None:
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive local terminal to enter credentials securely.")
    config = dotenv_values(ENV_PATH)
    url = input("Supabase project URL (Enter to keep existing): ").strip() or config.get("SUPABASE_URL")
    parsed = urlparse(url or "")
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Enter a valid HTTPS Supabase project URL.")
    secret = getpass("New Supabase secret/service-role key: ").strip()
    if not secret or secret == config.get("SUPABASE_SERVICE_ROLE_KEY") or secret.startswith("sb_publishable_"):
        raise ValueError("Enter a new server-side secret key, distinct from the previous key.")
    publishable = getpass("Supabase publishable/anon key (Enter to keep existing): ").strip() or config.get("SUPABASE_PUBLISHABLE_KEY")
    if not publishable or publishable == secret or publishable.startswith("sb_secret_"):
        raise ValueError("A separate publishable/anon key is required for user authentication.")
    set_key(str(ENV_PATH), "SUPABASE_URL", url)
    set_key(str(ENV_PATH), "SUPABASE_SERVICE_ROLE_KEY", secret)
    set_key(str(ENV_PATH), "SUPABASE_PUBLISHABLE_KEY", publishable)
    initialize_encryption()
    print("Saved Supabase settings to the local .env file.")


def check_local() -> bool:
    config = dotenv_values(ENV_PATH)
    checks = {
        "Supabase project URL": bool(config.get("SUPABASE_URL")),
        "Supabase server key": bool(config.get("SUPABASE_SERVICE_ROLE_KEY")),
        "Supabase publishable key": bool(config.get("SUPABASE_PUBLISHABLE_KEY")),
        "Fernet encryption": encryption_valid(config.get("ENCRYPTION_KEY")),
    }
    for name, ready in checks.items():
        print(f"{name}: {'configured' if ready else 'missing or invalid'}")
    return all(checks.values())


def check_supabase(client) -> bool:
    """Read zero rows from each expected schema to avoid exposing user data."""
    tables = {
        "user_keys": "user_id,provider,encrypted_key",
        "execution_runs": "id,pending_node_id,encrypted_checkpoint",
        "execution_node_attempts": "id",
        "execution_events": "id",
        "model_benchmarks": "id",
    }
    success = True
    for table, columns in tables.items():
        try:
            client.table(table).select(columns).limit(0).execute()
            print(f"{table}: accessible")
        except Exception:
            success = False
            print(f"{table}: inaccessible; check credentials and migrations")
    return success


def verify_app_sign_in(config, admin_client, email: str, password: str) -> str:
    public_client = create_client(
        config["SUPABASE_URL"], config["SUPABASE_PUBLISHABLE_KEY"],
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )
    response = public_client.auth.sign_in_with_password({"email": email, "password": password})
    if not response.session:
        raise RuntimeError("Supabase sign-in did not return a session.")
    return get_current_user_id(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=response.session.access_token),
        admin_client,
    )


def create_app_user(config, admin_client) -> bool:
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive local terminal to enter credentials securely.")
    if not config.get("SUPABASE_PUBLISHABLE_KEY"):
        raise RuntimeError("Configure the Supabase publishable key first.")

    print("Use an email address you own. This creates a confirmed account for your app.")
    email = input("App login email: ").strip()
    if not email:
        print("Enter your email address to create the app account.")
        return False
    password = getpass("Choose an app password: ")
    if not password or password != getpass("Repeat the app password: "):
        print("Passwords must be nonempty and match. Run setup again to retry.")
        return False

    new_user_id = None
    try:
        result = admin_client.auth.admin.create_user({
            "email": email, "password": password, "email_confirm": True,
        })
        new_user_id = str(result.user.id)
        print("App user created in Supabase Auth.")
    except AuthApiError as exc:
        if exc.code not in {"email_exists", "user_already_exists"}:
            print("Supabase could not create the app user. Check the email and your project's password requirements.")
            return False
        print("An app user already exists for this email. Testing the password you entered.")

    try:
        verified_id = verify_app_sign_in(config, admin_client, email, password)
    except Exception:
        print("Sign-in verification failed. Verify the password and confirm email sign-in is enabled in Supabase Auth.")
        return False
    if new_user_id and verified_id != new_user_id:
        print("Sign-in returned an unexpected user.")
        return False
    print("Sign-in test passed. The backend verified your Supabase Auth session.")
    return True


def connect_gemini(config, admin_client) -> None:
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive local terminal to enter credentials securely.")
    if not config.get("SUPABASE_PUBLISHABLE_KEY"):
        raise RuntimeError("Configure the Supabase publishable key first.")
    if not encryption_valid(config.get("ENCRYPTION_KEY")):
        raise RuntimeError("Configure valid Fernet encryption first.")
    email = input("Supabase Auth user email: ").strip()
    password = getpass("Supabase Auth user password: ")
    user_id = verify_app_sign_in(config, admin_client, email, password)
    existing = (admin_client.table("user_keys").select("provider").eq("user_id", user_id)
                .eq("provider", Provider.GEMINI.value).limit(1).execute())
    if existing.data and input("Replace the existing Gemini key? [y/N] ").strip().lower() != "y":
        print("Existing credential retained.")
        return
    gemini_key = getpass("Gemini API key: ").strip()
    if not gemini_key:
        raise ValueError("Gemini key cannot be empty.")
    save_provider_key(supabase=admin_client, user_id=user_id, provider=Provider.GEMINI, raw_api_key=gemini_key)
    print("Gemini credential encrypted and saved to your Supabase user vault.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--status", action="store_true", help="Check local configuration only")
    modes.add_argument("--initialize-encryption", action="store_true", help="Generate Fernet key only if invalid or absent")
    modes.add_argument("--configure", action="store_true", help="Enter Supabase keys locally")
    modes.add_argument("--check-supabase", action="store_true", help="Live read-only schema check")
    modes.add_argument("--create-app-user", action="store_true", help="Create and test a Supabase Auth user with private local prompts")
    modes.add_argument("--connect-gemini", action="store_true", help="Sign in and store a Gemini key in the user's vault")
    args = parser.parse_args()
    try:
        if args.status:
            return 0 if check_local() else 1
        if args.initialize_encryption:
            initialize_encryption()
            return 0
        if args.configure:
            configure_supabase()
            return 0
        config = dotenv_values(ENV_PATH)
        if not config.get("SUPABASE_URL") or not config.get("SUPABASE_SERVICE_ROLE_KEY"):
            print("Configure Supabase first.")
            return 1
        admin_client = create_client(config["SUPABASE_URL"], config["SUPABASE_SERVICE_ROLE_KEY"])
        if args.check_supabase:
            return 0 if check_supabase(admin_client) else 1
        if args.create_app_user:
            return 0 if create_app_user(config, admin_client) else 1
        connect_gemini(config, admin_client)
        return 0
    except KeyboardInterrupt:
        print("Setup cancelled.")
    except Exception as exc:
        # Provider and auth errors may contain credentials or sensitive request data.
        print(f"Setup could not complete ({type(exc).__name__}). Check the selected mode and credentials.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
