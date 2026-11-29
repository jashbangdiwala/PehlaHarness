from pathlib import Path

# Absolute paths built from this file's location, so the bot works from any folder.
REPO_ROOT = Path(__file__).resolve().parent

# Model ID copied from openrouter.ai/models.
MODEL = "meta-llama/llama-3.3-70b-instruct"

# Longest reply the model may write. OpenRouter checks your credit against the
# worst-case cost before every call: 2048 tokens of Kimi K3.1 Pro is about $0.02.
MAX_TOKENS = 2048

# Most tokens the model can see in one call (prompt + reply), from its OpenRouter page.
# Only the viewer uses this today, to show how full the context is.
CONTEXT_WINDOW = 1_000_000

# A conversation (session) ends after this many minutes with no events in its domain.
# The next message then starts a fresh session with no earlier turns. /new ends one early.
SESSION_IDLE_MINUTES = 60

DB_PATH = REPO_ROOT / "Database" / "ea.db"
ALLOWED_ID_PATH = REPO_ROOT / "allowed_id.txt"
