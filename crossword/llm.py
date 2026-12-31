"""Gemini on Vertex AI, returning JSON that matches a schema.

Every agent takes an `llm` callable with this signature, so tests can pass a fake:
    llm(purpose, prompt, schema) -> dict
`purpose` decides the model and temperature (see SETTINGS).
"""

from __future__ import annotations

import json
import os
from collections import Counter

CREATOR_MODEL = os.environ.get("CREATOR_MODEL", "gemini-3.5-flash")
PLAYER_MODEL = os.environ.get("PLAYER_MODEL", "gemini-3.5-flash-lite")

# The player runs at temperature 0 and is never changed by the creator.
SETTINGS = {
    "sort": (CREATOR_MODEL, 0.0),
    "write": (CREATOR_MODEL, 0.8),
    "review": (CREATOR_MODEL, 0.0),
    "reflect": (CREATOR_MODEL, 0.2),
    "read": (PLAYER_MODEL, 0.0),
    "play": (PLAYER_MODEL, 0.0),
}


class Gemini:
    def __init__(self):
        from google import genai
        from google.genai import types

        project = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise SystemExit("Set GOOGLE_CLOUD_PROJECT to your Google Cloud project ID")
        self.types = types
        self.client = genai.Client(
            vertexai=True, project=project, location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(
                attempts=6, initial_delay=2.0, max_delay=40.0, http_status_codes=[429, 500, 502, 503, 504])),
        )
        self.usage: Counter = Counter()

    def __call__(self, purpose: str, prompt: str, schema: dict) -> dict:
        model, temperature = SETTINGS[purpose]
        config = self.types.GenerateContentConfig(
            temperature=temperature, response_mime_type="application/json", response_json_schema=schema)
        for attempt in range(3):
            response = self.client.models.generate_content(model=model, contents=prompt, config=config)
            u = response.usage_metadata
            if u:
                self.usage[f"{model} input"] += u.prompt_token_count or 0
                self.usage[f"{model} output"] += (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
            try:
                return json.loads(response.text or "")
            except json.JSONDecodeError:
                continue
        raise RuntimeError(f"{model} did not return valid JSON for '{purpose}' after 3 tries")
