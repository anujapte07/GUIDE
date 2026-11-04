"""
Shared OpenAI API client wrapper for the CSAW AHA 2026 qualifier pipeline.

Every call made through `call_openai()` is automatically logged to ai/ as a
timestamped Markdown transcript (full system prompt, user prompt, and raw
response) -- this is what the challenge's required "GenAI Transcripts"
deliverable is built from, and it means every pipeline script that uses
this helper gets logging for free, with no extra effort per call.

Requires:
    OPENAI_API_KEY set in the environment (never hardcode it here, never
    write it to a file).
    `pip install openai` -- use the SAME python interpreter you run the
    pipeline scripts with, e.g.:
        & "<oss-cad-suite>\\lib\\python3.exe" -m pip install openai
"""
import os
import sys
import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ssl_shim  # noqa: F401 -- patches _ssl before anything touches ssl
                   # (works around a gap in oss-cad-suite's bundled Python)

try:
    from openai import OpenAI
except ImportError:
    sys.exit(
        "The 'openai' package isn't installed for this interpreter.\n"
        "Run:  python -m pip install openai\n"
        "(use the SAME python you're running this script with)"
    )

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_LOG_DIR = REPO_ROOT / "ai"
AI_LOG_DIR.mkdir(exist_ok=True)

# Override with $env:OPENAI_MODEL if you want a different model.
DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")


def _get_client() -> OpenAI:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit(
            "OPENAI_API_KEY is not set in this terminal's environment.\n"
            'Run:  $env:OPENAI_API_KEY = "your-key-here"   (PowerShell)\n'
            "then re-run this script from the SAME window."
        )
    return OpenAI(api_key=key)


def call_openai(system_prompt: str, user_prompt: str, log_name: str,
                 model: str = None, temperature: float = 0.2) -> str:
    """
    Sends one prompt to the OpenAI API and returns the response text.
    Automatically writes a full transcript to ai/<timestamp>_<log_name>.md.
    """
    model = model or DEFAULT_MODEL
    client = _get_client()

    print(f"-> calling {model} for '{log_name}' ...")
    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    reply_text = response.choices[0].message.content

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = AI_LOG_DIR / f"{timestamp}_{log_name}.md"
    log_path.write_text(
        f"# AI interaction log: {log_name}\n\n"
        f"- **Timestamp:** {datetime.datetime.now().isoformat()}\n"
        f"- **Model:** {model}\n"
        f"- **Temperature:** {temperature}\n"
        f"- **Interface:** OpenAI Python API (openai>=1.0)\n\n"
        f"## System prompt\n\n```\n{system_prompt}\n```\n\n"
        f"## User prompt\n\n```\n{user_prompt}\n```\n\n"
        f"## Response\n\n```\n{reply_text}\n```\n",
        encoding="utf-8",
    )
    print(f"   logged to {log_path.relative_to(REPO_ROOT)}")

    return reply_text
