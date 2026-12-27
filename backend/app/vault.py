"""KMS adapter layer + field-level AES-256-GCM vault.

Contract (shared interface contract v1):
- POST /api/v1/vault/tokenize {type, value} -> {token}
- POST /api/v1/vault/detokenize {token, reason} (needs permission, audited)

Encryption: AES-256-GCM, 96-bit random nonce, key per version. The token
itself carries the ciphertext ("tok_v<version>_<base64url(nonce||ct||tag)>")
and the DB row records the key version, so key rotation never strands old
data: decryption always uses the key version recorded on the row.

KMS adapter: the vault never holds raw key material directly — it asks a
KMS adapter (protocol `KMSAdapter`) for the key of a version. The MVP
ships `FileKMS` (keys in a JSON file, one per version; dev/demo only —
production must swap in the HashiCorp Vault adapter, same interface).
SM4 is NOT implemented in the MVP: the contract marks it optional, and
the `gmssl` package is unmaintained / its license status is unclear, so
the adapter interface reserves `algorithm` for a future SM4 provider.
See README "What is mocked / not in the MVP".
"""
from __future__ import annotations

import base64
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FIELD_TYPES = ("name", "phone", "id_card", "bank_card", "address")


class KMSAdapter(Protocol):
    """Minimal KMS interface. Production: HashiCorp Vault adapter."""

    def get_key(self, version: int) -> bytes: ...

    def current_version(self) -> int: ...

    def rotate(self) -> int: ...

    def list_versions(self) -> list[int]: ...


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


class FileKMS:
    """File-backed KMS for dev/demo. Keys live in a JSON file
    {"1": "<base64 32-byte key>", ...} separate from the database
    (key/data separation). NEVER use in production."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(
            path or os.environ.get("KMS_KEYS_FILE") or "./data/kms-keys.json"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self._keys: dict[int, bytes] = {
                int(k): _b64d(v)
                for k, v in json.loads(self.path.read_text()).items()
            }
        else:
            self._keys = {}
        if not self._keys:
            self._keys[1] = AESGCM.generate_key(bit_length=256)
            self._save()

    def _save(self) -> None:
        self.path.write_text(
            json.dumps({str(k): _b64e(v) for k, v in self._keys.items()})
        )
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def get_key(self, version: int) -> bytes:
        try:
            return self._keys[version]
        except KeyError:
            raise KeyError(f"unknown KMS key version: {version}") from None

    def current_version(self) -> int:
        return max(self._keys)

    def rotate(self) -> int:
        new_version = max(self._keys) + 1
        self._keys[new_version] = AESGCM.generate_key(bit_length=256)
        self._save()
        return new_version

    def list_versions(self) -> list[int]:
        return sorted(self._keys)


class MemoryKMS:
    """In-memory KMS for tests (no files, no persistence)."""

    def __init__(self):
        self._keys: dict[int, bytes] = {1: AESGCM.generate_key(bit_length=256)}

    def get_key(self, version: int) -> bytes:
        try:
            return self._keys[version]
        except KeyError:
            raise KeyError(f"unknown KMS key version: {version}") from None

    def current_version(self) -> int:
        return max(self._keys)

    def rotate(self) -> int:
        new_version = max(self._keys) + 1
        self._keys[new_version] = AESGCM.generate_key(bit_length=256)
        return new_version

    def list_versions(self) -> list[int]:
        return sorted(self._keys)


class Vault:
    """Field-level tokenization. One instance per process; the KMS is
    injected so tests can use MemoryKMS and production can use Vault."""

    def __init__(self, kms: KMSAdapter):
        self.kms = kms

    def tokenize(self, field_type: str, value: str) -> tuple[str, str, int]:
        """Encrypt `value`; return (token, ciphertext_b64, key_version)."""
        if field_type not in FIELD_TYPES:
            raise ValueError(f"unsupported field type: {field_type}")
        version = self.kms.current_version()
        key = self.kms.get_key(version)
        nonce = secrets.token_bytes(12)
        ct = AESGCM(key).encrypt(nonce, value.encode("utf-8"), None)
        blob = nonce + ct
        token = f"tok_v{version}_{_b64e(blob)}"
        return token, _b64e(blob), version

    def detokenize(self, token: str) -> tuple[str, int]:
        """Decrypt `token`; return (plaintext, key_version)."""
        try:
            rest = token.removeprefix("tok_v")
            version_str, blob_b64 = rest.split("_", 1)
            version = int(version_str)
            blob = _b64d(blob_b64)
        except (ValueError, AttributeError):
            raise ValueError("malformed token") from None
        key = self.kms.get_key(version)
        nonce, ct = blob[:12], blob[12:]
        try:
            plain = AESGCM(key).decrypt(nonce, ct, None)
        except Exception:
            raise ValueError("decryption failed (tampered token?)") from None
        return plain.decode("utf-8"), version

    def rotate_key(self) -> int:
        return self.kms.rotate()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---- Masking (contract: phone 138****8000, name 王**) --------------------


def mask_phone(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) == 11:
        return f"{digits[:3]}****{digits[7:]}"
    return "****"


def mask_name(value: str) -> str:
    if not value:
        return "**"
    return value[0] + "*" * (len(value) - 1)


def mask_value(field_type: str, value: str) -> str:
    if field_type == "phone":
        return mask_phone(value)
    if field_type == "name":
        return mask_name(value)
    if field_type == "id_card":
        return value[:4] + "*" * (len(value) - 8) + value[-4:] if len(value) >= 8 else "****"
    if field_type == "bank_card":
        digits = "".join(ch for ch in value if ch.isdigit())
        return "**** **** **** " + digits[-4:] if len(digits) >= 4 else "****"
    if field_type == "address":
        return value[:6] + "****" if len(value) > 6 else "****"
    return "****"
