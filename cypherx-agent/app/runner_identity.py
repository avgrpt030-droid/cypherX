"""Validate GitHub-issued short-lived runner identity, never a public shared key."""
import re
import jwt
from fastapi import HTTPException

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "https://cypherx-main.onrender.com/internal/recovery"
REPO = "avgrpt030-droid/cypherX"
REPO_ID = "1491619292"
WORKFLOW_REF = REPO + "/.github/workflows/repair-runner.yml@refs/heads/main"
KEYS = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", lifespan=300, timeout=5)

def verify_identity(token, run_id):
    try:
        if len(token) > 16000 or not re.fullmatch(r"[0-9]+-[0-9]+", run_id):
            raise ValueError("Invalid identity")
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise ValueError("Invalid signing header")
        # Use only the cached trusted issuer key set; unknown kids fail closed
        # rather than forcing arbitrary refreshes of the external JWKS endpoint.
        key = next(k.key for k in KEYS.get_signing_keys() if k.key_id == header["kid"])
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE,
                            issuer=ISSUER, options={"require": ["exp", "iat", "nbf", "iss", "aud"]})
        required = {"repository": REPO, "repository_id": REPO_ID, "ref": "refs/heads/main",
                    "workflow_ref": WORKFLOW_REF, "runner_environment": "github-hosted",
                    "event_name": "workflow_dispatch"}
        if any(claims.get(k) != v for k, v in required.items()):
            raise ValueError("Unexpected runner identity")
        if str(claims.get("run_id")) + "-" + str(claims.get("run_attempt")) != run_id:
            raise ValueError("Run mismatch")
        if claims["exp"] - claims["iat"] > 600:
            raise ValueError("Excessive token lifetime")
    except Exception:
        raise HTTPException(401, "Unauthorized recovery runner") from None
