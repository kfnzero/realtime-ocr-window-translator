"""Claude Agent SDK 翻譯模組"""

import asyncio
import json
import logging
import re

from claude_agent_sdk import query
from claude_agent_sdk.types import AssistantMessage, ClaudeAgentOptions, ResultMessage

import config

log = logging.getLogger("translator")


async def _translate_batch_async(texts: list[str]) -> list[str]:
    """透過 claude-agent-sdk query() 批次翻譯文字。"""
    if not texts:
        return []

    texts_dict = {str(i): t for i, t in enumerate(texts)}
    texts_json = json.dumps(texts_dict, ensure_ascii=False)

    prompt = (
        f"請將以下{config.SOURCE_LANG_NAME}文本翻譯為{config.TARGET_LANG}，"
        f"以相同JSON格式回傳，key不變，value替換為翻譯結果：\n{texts_json}"
    )

    result_text = ""
    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(
            system_prompt=(
                "你是遊戲文本翻譯專家。嚴格以JSON回應，不添加任何解釋、markdown標記或多餘文字。"
                "保持簡潔自然的翻譯風格。只回傳JSON。"
            ),
            max_turns=1,
        ),
    ):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if hasattr(block, "text"):
                    result_text += block.text
        elif isinstance(message, ResultMessage):
            if message.result:
                result_text = message.result

    log.debug("Claude 原始回應:\n%s", result_text)

    # 提取 JSON
    result_text = result_text.strip()
    if "```" in result_text:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", result_text, re.DOTALL)
        if match:
            result_text = match.group(1).strip()

    # 找 JSON 物件
    brace_start = result_text.find("{")
    brace_end = result_text.rfind("}")
    if brace_start != -1 and brace_end != -1:
        result_text = result_text[brace_start:brace_end + 1]

    try:
        translated = json.loads(result_text)
        return [translated.get(str(i), texts[i]) for i in range(len(texts))]
    except json.JSONDecodeError as e:
        log.error("JSON 解析失敗: %s\n原始文字: %s", e, result_text)
        return list(texts)


def translate_batch(texts: list[str]) -> list[str]:
    """同步介面：批次翻譯文字。"""
    return asyncio.run(_translate_batch_async(texts))
