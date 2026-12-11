import os
from dotenv import load_dotenv
load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_REPO = os.getenv("GITHUB_REPO", "")
GITHUB_BASE_BRANCH = os.getenv("GITHUB_BASE_BRANCH", "main")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
TARGET_HEALTH_URL = os.getenv("TARGET_HEALTH_URL", "http://127.0.0.1:8088/health")
WORK_DIR = os.getenv("WORK_DIR", "./runtime")
CHECK_POLL_SECONDS = int(os.getenv("CHECK_POLL_SECONDS", "8"))
CHECK_TIMEOUT_SECONDS = int(os.getenv("CHECK_TIMEOUT_SECONDS", "600"))
DEPLOY_HEALTH_TIMEOUT_SECONDS = int(os.getenv("DEPLOY_HEALTH_TIMEOUT_SECONDS", "120"))
AUTO_DEPLOY = os.getenv("AUTO_DEPLOY", "false").lower() == "true"

MIN_CONFIDENCE = int(os.getenv("MIN_CONFIDENCE", "80"))
AUTO_MERGE = os.getenv("AUTO_MERGE", "false").lower() == "true"
COMPOSE_PROJECT = os.getenv("COMPOSE_PROJECT", "cypherx-target")
TARGET_CHECKOUT_URL = os.getenv("TARGET_CHECKOUT_URL", "http://127.0.0.1:8088/checkout")
