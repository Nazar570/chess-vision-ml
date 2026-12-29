from typing import List, Sequence, Tuple

import cv2
import fitz
import numpy as np
from PIL import Image

from app.core.config import MIN_BOARD_CONFIDENCE
from app.utils.geometry import BBox, overlap_ratio

RENDER_DPI = 200


def render_page(page, dpi: int = RENDER_DPI) -> Image.Image:
    pix = page.get_pixmap(dpi=dpi)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def _board_boxes(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    thresh = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, 11, 2
    )

    closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))

    boards = []
    for mask in (thresh, closed):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        found = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < 10000:
                continue

            x, y, w, h = cv2.boundingRect(c)
            aspect_ratio = w / float(h)
            overlaps = any(x < bx + bw and bx < x + w and y < by + bh and by < y + h for bx, by, bw, bh in boards)

            if 0.95 <= aspect_ratio <= 1.05 and not overlaps:
                found.append((x, y, w, h))
        boards.extend(found)

    boards.sort(key=lambda b: (b[1], b[0]))
    return boards


def crop_board(cv_img, box):
    x, y, w, h = box
    crop = cv_img[y:y+h, x:x+w]
    return cv2.resize(crop, (400, 400))


def slice_board_into_squares(rgb_board):
    square_size = 50
    squares = []

    for rank in range(8):
        for file in range(8):
            y1, y2 = rank * square_size, (rank + 1) * square_size
            x1, x2 = file * square_size, (file + 1) * square_size
            squares.append(Image.fromarray(rgb_board[y1:y2, x1:x2]))

    return squares


MIN_SCAN_GLYPHS = 120


def count_glyph_shapes(page, dpi: int = 100) -> int:
    gray = np.array(render_page(page, dpi).convert("L"))
    height = gray.shape[0]
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    lo, hi = max(3.0, height * 0.004), height * 0.03
    count = 0
    for _x, _y, w, h, area in stats[1:]:
        if lo <= h <= hi and 0.15 <= w / max(h, 1) <= 3.5 and area >= 4:
            count += 1
    return count


_MODEL_UNAVAILABLE = False


def _embedded_grid(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    dark = (gray < 96).astype(np.uint8) * 255
    closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        x, y, w, h = cv2.boundingRect(contour)
        if min(w, h) < min(gray.shape) * .65 or not .96 <= w / h <= 1.04:
            continue
        if cv2.contourArea(contour) < .94 * w * h:
            continue
        for inset in (.018, .008, .028, 0):
            dx, dy = round(w * inset), round(h * inset)
            box = (x + dx, y + dy, w - 2 * dx, h - 2 * dy)
            board = crop_board(rgb, box)
            grid = cv2.cvtColor(board, cv2.COLOR_RGB2GRAY).reshape(8, 50, 8, 50).transpose(0, 2, 1, 3)
            corners = np.stack([grid[:, :, a:a + 8, b:b + 8] for a in (4, 38) for b in (4, 38)])
            shades = np.median(corners.mean(axis=(3, 4)), axis=0)
            parity = np.indices((8, 8)).sum(axis=0) % 2 == 0
            a, b = shades[parity], shades[~parity]
            if max(np.quantile(a, .15) - np.quantile(b, .85),
                   np.quantile(b, .15) - np.quantile(a, .85)) >= 8:
                return board
    return None


def detect_embedded_diagrams(page, cache):
    global _MODEL_UNAVAILABLE
    if _MODEL_UNAVAILABLE:
        return []

    from app.services.chess_validation_service import board_from_placement
    from app.services.fen_service import build_fen_from_predictions

    found = []
    for image in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = bbox = image["bbox"]
        width, height = image["width"], image["height"]
        if min(width, height) < 96 or min(x1 - x0, y1 - y0) < 60 or not .86 <= width / height <= 1.16:
            continue
        a, b, c, d, _, _ = image["transform"]
        if a <= 0 or d <= 0 or abs(b) > .01 or abs(c) > .01:
            continue
        xref = image["xref"]
        key = xref or image["digest"]
        if key not in cache:
            try:
                if xref:
                    pix = fitz.Pixmap(page.parent, xref)
                    if pix.colorspace != fitz.csRGB:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    if pix.alpha:
                        pix = fitz.Pixmap(pix, 0)
                else:
                    pix = page.get_pixmap(clip=fitz.Rect(bbox), colorspace=fitz.csRGB)
                rgb = np.frombuffer(pix.samples_mv, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            except (RuntimeError, ValueError):
                continue
            board = _embedded_grid(rgb)
            cache[key] = None
            if board is not None:
                try:
                    from app.services.model_service import predict_squares

                    labels, confidence = predict_squares(slice_board_into_squares(board))
                except (FileNotFoundError, ImportError, RuntimeError) as exc:
                    print(f"Board classifier unavailable, image diagrams are skipped: {exc}")
                    _MODEL_UNAVAILABLE = True
                    return found
                if confidence >= MIN_BOARD_CONFIDENCE:
                    placement = build_fen_from_predictions(labels).split()[0]
                    playable = (board_from_placement(placement) is not None
                                or board_from_placement(placement, turn=False) is not None)
                    cache[key] = (placement, confidence, playable)
        if cache[key] is not None and not any(overlap_ratio(bbox, item[0]) > .8 for item in found):
            found.append((bbox, *cache[key]))
    return found


def detect_vision_diagrams(
    page,
    skip_boxes: Sequence[BBox] = (),
    min_confidence: float = MIN_BOARD_CONFIDENCE,
    dpi: int = RENDER_DPI,
) -> List[Tuple[BBox, str, float]]:
    global _MODEL_UNAVAILABLE
    if _MODEL_UNAVAILABLE:
        return []

    from app.services.chess_validation_service import board_from_placement
    from app.services.fen_service import basic_piece_sanity, build_fen_from_predictions

    pixmap = page.get_pixmap(dpi=dpi)
    rgb = np.frombuffer(pixmap.samples_mv, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
    boxes = _board_boxes(rgb)
    scale = 72.0 / dpi

    found: List[Tuple[BBox, str, float]] = []
    for x, y, w, h in boxes:
        bbox = (x * scale, y * scale, (x + w) * scale, (y + h) * scale)
        if any(overlap_ratio(bbox, skip) > 0.3 for skip in skip_boxes):
            continue
        if any(overlap_ratio(bbox, other[0]) > 0.3 for other in found):
            continue
        try:
            from app.services.model_service import predict_squares

            labels, confidence = predict_squares(slice_board_into_squares(crop_board(rgb, (x, y, w, h))))
        except (FileNotFoundError, ImportError, RuntimeError) as exc:
            print(f"Board classifier unavailable, image diagrams are skipped: {exc}")
            _MODEL_UNAVAILABLE = True
            return found
        if confidence < min_confidence or not basic_piece_sanity(labels):
            continue
        placement = build_fen_from_predictions(labels).split(" ")[0]
        if board_from_placement(placement) is None and board_from_placement(placement, turn=False) is None:
            continue
        found.append((bbox, placement, float(confidence)))
    return found
