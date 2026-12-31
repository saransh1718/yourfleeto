"""AI insights using Claude Sonnet 4.6 (deep reports) + Gemini 3 Flash (fast alerts).

The LLM key and SDK are resolved lazily so missing/expired AI credentials do
not prevent the rest of the API (auth, CRUD, tracking) from starting up.
"""
import os


def _build_chat(provider: str, model: str, system: str, session_id: str):
    api_key = os.environ.get("EMERGENT_LLM_KEY", "").strip()
    if not api_key:
        raise RuntimeError("AI features are not configured (missing EMERGENT_LLM_KEY)")
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
    except ImportError as exc:
        raise RuntimeError(f"AI SDK is unavailable: {exc}") from exc
    chat = LlmChat(
        api_key=api_key,
        session_id=session_id,
        system_message=system,
    ).with_model(provider, model)
    return chat, UserMessage


async def claude_summary(system: str, prompt: str, session_id: str) -> str:
    chat, UserMessage = _build_chat("anthropic", "claude-sonnet-4-6", system, session_id)
    resp = await chat.send_message(UserMessage(text=prompt))
    return resp if isinstance(resp, str) else str(resp)


async def gemini_flash(system: str, prompt: str, session_id: str) -> str:
    chat, UserMessage = _build_chat("gemini", "gemini-3-flash-preview", system, session_id)
    resp = await chat.send_message(UserMessage(text=prompt))
    return resp if isinstance(resp, str) else str(resp)
