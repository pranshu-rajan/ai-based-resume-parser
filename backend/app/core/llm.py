import json
import re
import os
from typing import Optional, Dict, Any
from groq import Groq
from app.config import settings
from app.core.logger import logger

class LLMOrchestrator:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or settings.GROQ_API_KEY
        self.model = (model or "").strip() or None
        self.client = None
        if self.api_key:
            try:
                self.client = Groq(api_key=self.api_key)
            except Exception as e:
                logger.warning(f"Groq client initialization warning: {e}")

    def verify_key(self) -> Dict[str, Any]:
        """Validate the configured Groq API key and list available chat models."""
        if not self.client:
            return {
                "valid": False,
                "model_count": 0,
                "available_models": [],
                "detail": "No Groq API key configured.",
            }
        try:
            models_page = self.client.models.list()
            model_ids = sorted(
                m.id for m in getattr(models_page, "data", []) if getattr(m, "id", None)
            )
            return {
                "valid": True,
                "model_count": len(model_ids),
                "available_models": model_ids,
                "detail": f"Groq API key verified ({len(model_ids)} models available).",
            }
        except Exception as e:
            logger.warning(f"Groq key verification failed: {e}")
            return {
                "valid": False,
                "model_count": 0,
                "available_models": [],
                "detail": f"Groq key verification failed: {e}",
            }

    def call_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        mock_fallback_handler = None
    ) -> Dict[str, Any]:
        """
        Call LLM expecting a strict JSON response.
        If no API key is configured or Groq is unreachable, gracefully fallback.
        """
        if not self.client:
            if mock_fallback_handler:
                return mock_fallback_handler(user_prompt)
            raise ValueError("No Groq API key configured. Provide an API key in settings or UI.")

        target_model = model or self.model or settings.DEFAULT_GROQ_MODEL
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]

        try:
            response = self.client.chat.completions.create(
                model=target_model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.2,
                max_tokens=4096
            )
            raw_content = response.choices[0].message.content
            return self._parse_json_safely(raw_content)
        except Exception as e:
            # Try fallback model if rate limit or model decommissioned
            logger.warning(f"Primary model {target_model} call error: {e}. Attempting fallback model...")
            try:
                fallback_model = settings.FALLBACK_GROQ_MODEL
                response = self.client.chat.completions.create(
                    model=fallback_model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=0.2,
                    max_tokens=4096
                )
                raw_content = response.choices[0].message.content
                return self._parse_json_safely(raw_content)
            except Exception as e2:
                logger.error(f"Fallback model failed: {e2}")
                if mock_fallback_handler:
                    logger.info("Engaging offline heuristic evaluation engine.")
                    return mock_fallback_handler(user_prompt)
                raise e2

    def stream_completion(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None
    ):
        """
        Stream tokens from Groq LLM (openai/gpt-oss-120b).
        Yields individual text token deltas in real-time.
        """
        if not self.client:
            yield "No Groq API key configured. Provide an API key in settings or UI."
            return

        target_model = model or self.model or settings.DEFAULT_GROQ_MODEL
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]

        try:
            stream = self.client.chat.completions.create(
                model=target_model,
                messages=messages,
                stream=True,
                temperature=0.3,
                max_tokens=4096
            )
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            logger.warning(f"Streaming with primary model {target_model} error: {e}. Attempting fallback...")
            try:
                fallback_stream = self.client.chat.completions.create(
                    model=settings.FALLBACK_GROQ_MODEL,
                    messages=messages,
                    stream=True,
                    temperature=0.3,
                    max_tokens=4096
                )
                for chunk in fallback_stream:
                    if chunk.choices and chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content
            except Exception as e2:
                logger.error(f"Fallback streaming error: {e2}")
                yield f"\n[Streaming error: {e2}]"

    def _parse_json_safely(self, text: str) -> Dict[str, Any]:
        """Strip markdown fences and parse json."""
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        elif text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
        return json.loads(text)
