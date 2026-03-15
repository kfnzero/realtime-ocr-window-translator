"""Claude Agent SDK 翻譯模組 — 圖片直接丟 Claude 做 OCR + 翻譯"""

import asyncio
import json
import logging
import os
import re

from claude_agent_sdk import query
from claude_agent_sdk.types import AssistantMessage, ClaudeAgentOptions, ResultMessage

import config

log = logging.getLogger("translator")


class TranslateResult:
    """單筆 OCR + 翻譯結果"""
    __slots__ = ("x", "y", "w", "h", "original", "translation")

    def __init__(self, x: int, y: int, w: int, h: int, original: str, translation: str):
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.original = original
        self.translation = translation


async def _ocr_and_translate_async(image_path: str) -> list[TranslateResult]:
    """將截圖交給 Claude，一次完成 OCR 辨識 + 翻譯。"""
    abs_path = os.path.abspath(image_path).replace("\\", "/")

    prompt = (
        f"請讀取圖片 {abs_path}，找出圖片中所有{config.SOURCE_LANG_NAME}文字。\n"
        f"對每段文字，回傳其在圖片中的像素座標位置和{config.TARGET_LANG}翻譯。\n"
        f"嚴格以下列 JSON 格式回應，不要加任何解釋：\n"
        f'[{{"x":左上角x,"y":左上角y,"w":寬度,"h":高度,"original":"原文","translation":"翻譯"}}]\n'
        f"如果沒有找到任何文字，回傳空陣列 []。"
    )

    result_text = ""
    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(
            system_prompt=(
                "你是遊戲畫面文字辨識與翻譯專家。你會使用 Read 工具讀取圖片，"
                "精確辨識圖片中的文字位置（像素座標）並翻譯。"
                "只回傳 JSON，不添加任何解釋或 markdown 標記。"
            ),
            max_turns=3,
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
    # 移除 markdown code block
    if "```" in result_text:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", result_text, re.DOTALL)
        if match:
            result_text = match.group(1).strip()

    # 嘗試找到 JSON 陣列
    bracket_start = result_text.find("[")
    bracket_end = result_text.rfind("]")
    if bracket_start != -1 and bracket_end != -1:
        result_text = result_text[bracket_start:bracket_end + 1]

    try:
        items = json.loads(result_text)
    except json.JSONDecodeError as e:
        log.error("JSON 解析失敗: %s\n原始文字: %s", e, result_text)
        return []

    results = []
    for item in items:
        try:
            results.append(TranslateResult(
                x=int(item["x"]),
                y=int(item["y"]),
                w=int(item["w"]),
                h=int(item["h"]),
                original=item.get("original", ""),
                translation=item.get("translation", ""),
            ))
        except (KeyError, ValueError) as e:
            log.warning("跳過無效項目: %s (%s)", item, e)
    return results


def ocr_and_translate(image_path: str) -> list[TranslateResult]:
    """同步介面：截圖 OCR + 翻譯。"""
    return asyncio.run(_ocr_and_translate_async(image_path))
