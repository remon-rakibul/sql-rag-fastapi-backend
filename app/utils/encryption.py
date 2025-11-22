"""Encryption utilities for storing sensitive data like MySQL connection strings."""
from cryptography.fernet import Fernet
from app.core.config import settings
import base64


def get_encryption_key() -> bytes:
    """Get or generate encryption key."""
    if settings.ENCRYPTION_KEY:
        # Use provided key (must be valid Fernet key)
        key = settings.ENCRYPTION_KEY
        if isinstance(key, str):
            return key.encode()
        return key
    else:
        # Generate a new key (for development only)
        import warnings
        warnings.warn(
            "ENCRYPTION_KEY not set. Using generated key. "
            "This is insecure for production! Set ENCRYPTION_KEY in your environment.",
            UserWarning
        )
        return Fernet.generate_key()


def encrypt_string(plaintext: str) -> str:
    """Encrypt a string using Fernet symmetric encryption."""
    try:
        key = get_encryption_key()
        f = Fernet(key)
        encrypted_bytes = f.encrypt(plaintext.encode())
        return base64.b64encode(encrypted_bytes).decode()
    except Exception as e:
        raise ValueError(f"Encryption failed: {str(e)}")


def decrypt_string(encrypted: str) -> str:
    """Decrypt a string encrypted with encrypt_string."""
    try:
        key = get_encryption_key()
        f = Fernet(key)
        encrypted_bytes = base64.b64decode(encrypted.encode())
        decrypted_bytes = f.decrypt(encrypted_bytes)
        return decrypted_bytes.decode()
    except Exception as e:
        raise ValueError(f"Decryption failed: {str(e)}")

