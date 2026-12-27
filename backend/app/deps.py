"""Shared FastAPI dependencies: the Vault singleton.

The vault is built once per process from the configured KMS (FileKMS by
default). Tests replace it with a MemoryKMS vault via `set_vault` before
importing the app (see tests/conftest.py).
"""
from __future__ import annotations

from .vault import FileKMS, Vault

_VAULT: Vault | None = None


def get_vault() -> Vault:
    global _VAULT
    if _VAULT is None:
        _VAULT = Vault(FileKMS())
    return _VAULT


def set_vault(vault: Vault) -> None:
    global _VAULT
    _VAULT = vault
