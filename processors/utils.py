import base64
import cv2
import numpy as np
from PIL import Image
import io


def encode_image_to_base64(image: np.ndarray) -> str:
    """Encode an OpenCV image (BGR or BGRA) to a base64 PNG string."""
    if image.shape[2] == 4:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA))
    else:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    buffer = io.BytesIO()
    pil_image.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode('utf-8')


def decode_base64_to_image(b64_string: str) -> np.ndarray:
    """Decode a base64 PNG string to an OpenCV image (BGRA)."""
    img_data = base64.b64decode(b64_string)
    pil_image = Image.open(io.BytesIO(img_data)).convert('RGBA')
    return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGBA2BGRA)


def load_image(filepath: str) -> np.ndarray:
    """Load an image file as an OpenCV BGRA array."""
    pil_image = Image.open(filepath).convert('RGBA')
    return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGBA2BGRA)


def save_image(image: np.ndarray, filepath: str):
    """Save an OpenCV image (BGR or BGRA) as PNG."""
    if image.shape[2] == 4:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA))
    else:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    pil_image.save(filepath, format='PNG')


def non_maximum_suppression(boxes, overlap_thresh=0.3):
    """Apply NMS to merge overlapping bounding boxes.

    Args:
        boxes: list of (x, y, w, h) tuples
        overlap_thresh: IoU threshold for suppression

    Returns:
        Filtered list of (x, y, w, h) tuples.
    """
    if len(boxes) == 0:
        return []

    rects = np.array(boxes, dtype=np.float32)
    x1 = rects[:, 0]
    y1 = rects[:, 1]
    x2 = rects[:, 0] + rects[:, 2]
    y2 = rects[:, 1] + rects[:, 3]
    areas = rects[:, 2] * rects[:, 3]

    order = areas.argsort()[::-1]
    keep = []

    while order.size > 0:
        i = order[0]
        keep.append(i)

        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0, xx2 - xx1)
        h = np.maximum(0, yy2 - yy1)
        intersection = w * h

        iou = intersection / (areas[i] + areas[order[1:]] - intersection + 1e-6)

        remaining = np.where(iou <= overlap_thresh)[0]
        order = order[remaining + 1]

    return [tuple(rects[i].astype(int)) for i in keep]
