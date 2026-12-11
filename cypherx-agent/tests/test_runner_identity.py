import time
from types import SimpleNamespace
from unittest.mock import patch
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from app import runner_identity as identity

def test_signature_and_exact_repository_workflow_run():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    claims = {"iss": identity.ISSUER, "aud": identity.AUDIENCE, "iat": now, "nbf": now,
              "exp": now + 300, "repository": identity.REPO, "repository_id": identity.REPO_ID,
              "ref": "refs/heads/main", "workflow_ref": identity.WORKFLOW_REF,
              "runner_environment": "github-hosted", "event_name": "workflow_dispatch",
              "run_id": "123", "run_attempt": "1"}
    def encode(changes=None, signing_key=key):
        return jwt.encode({**claims, **(changes or {})}, signing_key, algorithm="RS256",
                          headers={"kid": "trusted-test"})
    with patch.object(identity.KEYS, "get_signing_keys", return_value=[SimpleNamespace(key=key.public_key(), key_id="trusted-test")]):
        identity.verify_identity(encode(), "123-1")
        for changes in ({"repository_id": "999"}, {"ref": "refs/heads/other"},
                        {"workflow_ref": "other"}, {"aud": "other"}, {"exp": now - 1},
                        {"runner_environment": "self-hosted"}, {"event_name": "pull_request"},
                        {"iss": "https://example.invalid"}, {"exp": now + 3600}):
            with pytest.raises(HTTPException) as exc:
                identity.verify_identity(encode(changes), "123-1")
            assert exc.value.status_code == 401
        with pytest.raises(HTTPException):
            identity.verify_identity(encode(), "124-1")
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with pytest.raises(HTTPException):
            identity.verify_identity(encode(signing_key=other), "123-1")
