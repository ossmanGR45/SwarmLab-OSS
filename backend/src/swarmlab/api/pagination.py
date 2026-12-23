"""Signed, process-local tokens for REST results and pagination."""

import binascii
import hmac
import secrets
from base64 import b64decode, urlsafe_b64encode

from .boundary import ApiProblem


class SignedTokens:
    def __init__(self) -> None:
        self._secret = secrets.token_bytes(32)

    def encode(self, payload: bytes) -> str:
        signature = hmac.digest(self._secret, payload, "sha256")
        return urlsafe_b64encode(payload + signature).rstrip(b"=").decode("ascii")

    def read(self, token: str) -> bytes:
        raw = b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        payload = raw[:-32]
        if not hmac.compare_digest(token, self.encode(payload)):
            raise ValueError("invalid signed token")
        return payload


class Cursors:
    def __init__(self) -> None:
        self._tokens = SignedTokens()

    def encode(self, scope: str, index: int) -> str:
        return self._tokens.encode(f"{scope}/{index}".encode("ascii"))

    def read(self, token: str | None, scope: str, default: int) -> int:
        if token is None:
            return default
        try:
            payload = self._tokens.read(token)
            token_scope, index_text = payload.decode("ascii").rsplit("/", 1)
            index = int(index_text)
            if (
                token_scope != scope
                or not default < index <= 2**63 - 1
                or token != self.encode(scope, index)
            ):
                raise ValueError("invalid scope or index")
        except (ValueError, binascii.Error) as exc:
            raise ApiProblem(
                422, "invalid_cursor", "Cursor is invalid for this collection."
            ) from exc
        return index
