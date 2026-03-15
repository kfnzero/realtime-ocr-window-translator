"""Claude Agent SDK 翻譯模組"""

import asyncio
import json
import logging
import os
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


def _extract_json(text: str) -> str:
    """從回應中提取 JSON 字串。"""
    text = text.strip()
    if "```" in text:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if match:
            text = match.group(1).strip()
    brace_start = text.find("{")
    brace_end = text.rfind("}")
    if brace_start != -1 and brace_end != -1:
        text = text[brace_start:brace_end + 1]
    return text


async def _detect_content_area_async(image_path: str, img_w: int, img_h: int) -> tuple[int, int, int, int] | None:
    """讓 Claude 分析截圖，回傳主要內容區域 (x, y, w, h)，排除瀏覽器 UI。"""
    abs_path = os.path.abspath(image_path).replace("\\", "/")

    prompt = (
        f"請讀取圖片 {abs_path}（尺寸 {img_w}x{img_h} 像素），"
        "判斷這個視窗截圖的主要內容區域。\n\n"
        "需要排除的元素：\n"
        "- 瀏覽器 UI：網址列、書籤列、分頁列、狀態列、捲軸\n"
        "- 網頁 UI：網站的頂部導航列、頁首標題、頁尾、側邊欄、廣告\n"
        "- 漫畫閱讀器：作品標題、章節標題、頁碼、翻頁按鈕、評論區\n\n"
        "只保留實際的圖片/漫畫/遊戲畫面內容。\n"
        "如果是漫畫，只框選漫畫格子的區域，排除周圍的留白和標題文字。\n"
        "如果整張圖都是內容（例如遊戲全螢幕），回傳整張圖的範圍。\n\n"
        '嚴格以 JSON 格式回傳：{"x":左上角x,"y":左上角y,"w":寬度,"h":高度}\n'
        "座標單位為像素，不要加任何解釋。"
    )

    result_text = ""
    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(
            system_prompt=(
                "你是圖片分析專家。分析截圖中的 UI 佈局，精確辨識主要內容區域的像素座標。"
                "只回傳 JSON，不添加任何解釋。"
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

    log.debug("內容區域偵測回應:\n%s", result_text)

    try:
        data = json.loads(_extract_json(result_text))
        x, y, w, h = int(data["x"]), int(data["y"]), int(data["w"]), int(data["h"])
        # 安全邊界檢查
        x = max(0, min(x, img_w - 1))
        y = max(0, min(y, img_h - 1))
        w = min(w, img_w - x)
        h = min(h, img_h - y)
        if w > 50 and h > 50:
            return (x, y, w, h)
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        log.warning("內容區域解析失敗: %s", e)

    return None


def detect_content_area(image_path: str, img_w: int, img_h: int) -> tuple[int, int, int, int] | None:
    """同步介面：偵測主要內容區域。"""
    return asyncio.run(_detect_content_area_async(image_path, img_w, img_h))
