import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.services.pdf_service import _board_boxes


def board_page(gap):
    page = Image.new("RGB", (700, 700), "white")
    draw = ImageDraw.Draw(page)
    draw.rectangle((100, 100, 507, 507), outline="black", width=4)
    for rank in range(8):
        for file in range(8):
            if (rank + file) % 2:
                x, y = 104 + file * 50, 104 + rank * 50
                for offset in range(4, 46, 6):
                    draw.line((x + offset, y + 4, x + 4, y + offset), fill="black")
    for rank in range(1, 8):
        if gap:
            y = 104 + rank * 50
            draw.rectangle((90, y, 520, y + gap - 1), fill="white")
    return np.array(page)


@pytest.mark.parametrize("gap", [0, 1, 2])
def test_board_frame_is_found_despite_thin_gaps_between_ranks(gap):
    boxes = _board_boxes(board_page(gap))

    assert len(boxes) == 1
    assert boxes[0] == pytest.approx((100, 100, 408, 408), abs=2)


def test_wide_gaps_do_not_make_a_board():
    assert _board_boxes(board_page(12)) == []
