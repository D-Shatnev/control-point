"""bytes → np.ndarray для YOLODetector."""

from __future__ import annotations

import cv2
import numpy as np


def decode_image(data: bytes) -> np.ndarray:
    """Декодировать байты изображения в BGR-массив uint8.

    Raises:
        ValueError: если изображение не удалось декодировать.
    """
    array = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось декодировать изображение")
    return image