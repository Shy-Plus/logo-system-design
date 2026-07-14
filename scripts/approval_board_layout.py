#!/usr/bin/env python3
"""Pure deterministic layout for exact-SVG master approval boards."""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw


BOARD_SIZE = (1920, 1080)


def compose_approval_board(
    *,
    display_name: str,
    primary: list[str],
    symbol: Image.Image,
    wordmark: Image.Image,
    font_book: Any,
    copy: dict[str, str],
    symbol_sha256: str,
    wordmark_sha256: str,
) -> Image.Image:
    board = Image.new("RGB", BOARD_SIZE, "#F4F2EC")
    draw = ImageDraw.Draw(board)
    font = font_book.get(28, True)
    small = font_book.get(20)
    draw.text((80, 52), f"{display_name}  |  {copy['title']}", font=font, fill="#111827")
    draw.text((80, 94), copy["explanation"], font=small, fill="#4B5563")
    draw.rounded_rectangle((80, 150, 860, 900), radius=28, fill="#FFFFFF", outline="#CBD5E1", width=2)
    draw.rounded_rectangle((900, 150, 1840, 650), radius=28, fill="#FFFFFF", outline="#CBD5E1", width=2)
    board.paste(symbol, (470 - symbol.width // 2, 230), symbol)
    board.paste(wordmark, (1370 - wordmark.width // 2, 310), wordmark)
    draw.text((112, 174), copy["symbol"], font=small, fill="#64748B")
    draw.text((932, 174), copy["wordmark"], font=small, fill="#64748B")
    draw.text((932, 700), copy["palette"], font=small, fill="#64748B")
    color_width = min(240, max(120, 820 // len(primary)))
    for index, color in enumerate(primary):
        x = 932 + index * color_width
        draw.rounded_rectangle((x, 750, x + color_width - 20, 870), radius=18, fill=color)
        draw.text((x, 888), color, font=small, fill="#111827")
    draw.text((80, 982), f"{copy['symbol_hash_label']} {symbol_sha256}", font=small, fill="#64748B")
    draw.text((900, 982), f"{copy['wordmark_hash_label']} {wordmark_sha256}", font=small, fill="#64748B")
    return board
