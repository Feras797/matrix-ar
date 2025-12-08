"""
Claude AI Agent Integration.

Provides Claude-powered AI assistant capabilities via LiteLLM.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from typing import Any, Callable

from matrix_ar.constants import DEFAULT_CLAUDE_MODEL

logger = logging.getLogger(__name__)


def build_tool_schema(tools: list[Callable]) -> list[dict[str, Any]]:
    """
    Build OpenAI-compatible tool schema from Python functions.

    Args:
        tools: List of callable tools with type hints and docstrings.

    Returns:
        List of tool definitions for LLM API.
    """
    tools_for_llm = []

    for tool in tools:
        sig = inspect.signature(tool)
        params = {}
        required = []

        for name, param in sig.parameters.items():
            param_type = "string"
            if param.annotation != inspect.Parameter.empty:
                if param.annotation == int:
                    param_type = "integer"
                elif param.annotation == float:
                    param_type = "number"
                elif param.annotation == bool:
                    param_type = "boolean"

            params[name] = {"type": param_type}
            if param.default == inspect.Parameter.empty:
                required.append(name)

        tools_for_llm.append({
            "type": "function",
            "function": {
                "name": tool.__name__,
                "description": tool.__doc__ or "",
                "parameters": {
                    "type": "object",
                    "properties": params,
                    "required": required,
                },
            },
        })

    return tools_for_llm


async def invoke_claude_agent(
    user_message: str,
    tools: list[Callable] | None = None,
    system_instruction: str | None = None,
    model: str = DEFAULT_CLAUDE_MODEL,
    max_tokens: int = 4096,
) -> str:
    """
    Send message to Claude Agent and get response.

    Args:
        user_message: The user's voice command/query.
        tools: Optional list of callable tools for the agent.
        system_instruction: Optional system instruction for the agent.
        model: Claude model to use.
        max_tokens: Maximum tokens in response.

    Returns:
        The agent's response as a string.
    """
    try:
        import litellm
    except ImportError:
        logger.error("litellm not installed. Run: pip install litellm")
        return "Agent not available - missing dependencies"

    try:
        # Build messages
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})

        # Prefix for concise responses suitable for glasses display
        prefixed_message = "Reply in under 200 chars. Key facts only, no filler. " + user_message
        messages.append({"role": "user", "content": prefixed_message})

        # Build tool schema
        tools_for_llm = build_tool_schema(tools) if tools else None

        # Call Claude via LiteLLM
        logger.info(f"Calling Claude with: {user_message[:50]}...")
        response = await litellm.acompletion(
            model=model,
            messages=messages,
            tools=tools_for_llm,
            max_tokens=max_tokens,
        )

        assistant_message = response.choices[0].message

        # Handle tool calls if present
        if hasattr(assistant_message, "tool_calls") and assistant_message.tool_calls:
            logger.info(f"Executing {len(assistant_message.tool_calls)} tool(s)...")
            tool_results = []

            for tool_call in assistant_message.tool_calls:
                func_name = tool_call.function.name
                func_args = json.loads(tool_call.function.arguments)
                logger.info(f"Tool: {func_name}({func_args})")

                # Find and execute the tool
                result = None
                if tools:
                    for tool in tools:
                        if tool.__name__ == func_name:
                            if asyncio.iscoroutinefunction(tool):
                                result = await tool(**func_args)
                            else:
                                result = tool(**func_args)
                            break

                tool_results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result) if result else "Tool not found",
                })

            # Add assistant message with tool calls
            messages.append({
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in assistant_message.tool_calls
                ],
            })
            messages.extend(tool_results)

            # Get final response after tool execution
            response = await litellm.acompletion(
                model=model,
                messages=messages,
                tools=tools_for_llm,
                max_tokens=max_tokens,
            )
            assistant_message = response.choices[0].message

        return assistant_message.content or "No response from agent"

    except Exception as e:
        logger.error(f"Agent error: {e}")
        return f"Agent error: {str(e)}"
