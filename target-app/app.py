import os
import time
import traceback
import logging
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException, Header
import hmac
from pydantic import BaseModel

app = FastAPI(title="CypherX Demo Checkout API")
BUG_MODE = os.getenv("BUG_MODE", "false").lower() == "true"
WEBHOOK_URL = os.getenv("CYPHERX_WEBHOOK_URL", "http://127.0.0.1:8090/webhook/error")
WEBHOOK_SECRET = os.getenv("CYPHERX_WEBHOOK_SECRET", "")

class CheckoutRequest(BaseModel):
    cart_id: str

def notify_cypherx(exc: Exception, endpoint: str):
    event = {
        "service": "checkout-api",
        "endpoint": endpoint,
        "error_message": f"{type(exc).__name__}: {str(exc)}",
        "stack_trace": traceback.format_exc()[-12000:],
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "severity": "critical",
    }
    try:
        response = requests.post(
            WEBHOOK_URL,
            json=event,
            headers={"X-CypherX-Secret": WEBHOOK_SECRET},
            timeout=2,
            allow_redirects=False,
        )
        response.raise_for_status()
        return response.status_code == 200
    except requests.RequestException:
        # The target application must not hang because the incident service is unavailable.
        logging.getLogger(__name__).warning("CypherX incident delivery failed")
        return False

@app.get("/")
def index():
    return {"service": "checkout-api", "bug_mode": BUG_MODE}

@app.get("/health")
def health():
    return {"status": "ok", "service": "checkout-api"}

@app.post("/admin/bug-mode/on")
def turn_bug_on(x_cypherx_secret: str = Header(default="")):
    if not WEBHOOK_SECRET or not hmac.compare_digest(x_cypherx_secret, WEBHOOK_SECRET):
        raise HTTPException(401, "Unauthorized")
    global BUG_MODE
    BUG_MODE = True
    return {"bug_mode": True, "message": "Demo failure injected"}

@app.post("/admin/bug-mode/off")
def turn_bug_off(x_cypherx_secret: str = Header(default="")):
    if not WEBHOOK_SECRET or not hmac.compare_digest(x_cypherx_secret, WEBHOOK_SECRET):
        raise HTTPException(401, "Unauthorized")
    global BUG_MODE
    BUG_MODE = False
    return {"bug_mode": False, "message": "Demo failure disabled"}

@app.post("/checkout")
def checkout(request: CheckoutRequest):
    try:
        cart = {"cart_id": request.cart_id, "total": 1499}
        if BUG_MODE:
            cart = None

        # Intentional defect for hackathon demonstration:
        # the injected failure makes cart None before reading cart["total"].
        if cart is None:
            if os.getenv("DEMO_UNSAFE_FAILURE", "false").lower() == "true":
                raise RuntimeError("Injected checkout failure")
            raise HTTPException(409, "Cart unavailable")
        total = cart["total"]
        return {"status": "success", "order_id": "ORD-" + request.cart_id, "total": total}
    except HTTPException:
        raise
    except Exception as exc:
        delivered = notify_cypherx(exc, "/checkout")
        raise HTTPException(status_code=500, detail="Checkout failed; incident reported" if delivered else "Checkout failed; incident delivery failed")
