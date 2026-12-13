"""Load a project-root .env into os.environ (optional; needs python-dotenv).

Only the CLI imports this, and only API keys for the opt-in network features
(HF_API_TOKEN, ANTHROPIC_API_KEY) are ever read from it.
"""
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
