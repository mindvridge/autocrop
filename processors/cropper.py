import cv2
import numpy as np
from .utils import non_maximum_suppression


class ElementCropper:
    """Detect and crop individual UI elements from an image."""

    def detect_elements(self, image: np.ndarray, min_size: int = 50,
                        padding: int = 10, nms_thresh: float = 0.3) -> list[dict]:
        """Auto-detect UI element bounding boxes using contour analysis.

        Args:
            image: BGRA numpy array
            min_size: Minimum width/height in pixels to keep
            padding: Padding around each detected element
            nms_thresh: NMS overlap threshold

        Returns:
            List of dicts with keys: id, x, y, w, h, selected
        """
        if image.shape[2] == 4:
            bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        else:
            bgr = image.copy()

        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        thresh = cv2.adaptiveThreshold(
            blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 11, 2
        )

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        dilated = cv2.dilate(thresh, kernel, iterations=3)

        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        h_img, w_img = image.shape[:2]
        boxes = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if w >= min_size and h >= min_size:
                if w * h < w_img * h_img * 0.95:
                    boxes.append((x, y, w, h))

        boxes = non_maximum_suppression(boxes, nms_thresh)

        boxes.sort(key=lambda b: (b[1], b[0]))

        elements = []
        for i, (x, y, w, h) in enumerate(boxes):
            px = max(0, x - padding)
            py = max(0, y - padding)
            pw = min(w_img - px, w + 2 * padding)
            ph = min(h_img - py, h + 2 * padding)

            elements.append({
                'id': i + 1,
                'x': px,
                'y': py,
                'w': pw,
                'h': ph,
                'selected': True,
            })

        return elements

    def detect_elements_edge(self, image: np.ndarray, min_size: int = 50,
                             padding: int = 10, nms_thresh: float = 0.3) -> list[dict]:
        """Detect elements using Canny edge detection (alternative method).

        Args:
            image: BGRA numpy array
            min_size: Minimum width/height in pixels
            padding: Padding around detected elements
            nms_thresh: NMS overlap threshold

        Returns:
            List of dicts with keys: id, x, y, w, h, selected
        """
        if image.shape[2] == 4:
            bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        else:
            bgr = image.copy()

        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        edges = cv2.Canny(blurred, 50, 150)

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        dilated = cv2.dilate(edges, kernel, iterations=3)

        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        h_img, w_img = image.shape[:2]
        boxes = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if w >= min_size and h >= min_size:
                if w * h < w_img * h_img * 0.95:
                    boxes.append((x, y, w, h))

        boxes = non_maximum_suppression(boxes, nms_thresh)
        boxes.sort(key=lambda b: (b[1], b[0]))

        elements = []
        for i, (x, y, w, h) in enumerate(boxes):
            px = max(0, x - padding)
            py = max(0, y - padding)
            pw = min(w_img - px, w + 2 * padding)
            ph = min(h_img - py, h + 2 * padding)

            elements.append({
                'id': i + 1,
                'x': px,
                'y': py,
                'w': pw,
                'h': ph,
                'selected': True,
            })

        return elements

    def crop_elements(self, image: np.ndarray, elements: list[dict]) -> list[np.ndarray]:
        """Crop selected elements from the image.

        Args:
            image: BGRA numpy array
            elements: List of element dicts (x, y, w, h, selected)

        Returns:
            List of cropped BGRA images (only for selected elements).
        """
        crops = []
        h_img, w_img = image.shape[:2]

        for elem in elements:
            if not elem.get('selected', True):
                continue

            x = max(0, int(elem['x']))
            y = max(0, int(elem['y']))
            w = int(elem['w'])
            h = int(elem['h'])

            x2 = min(x + w, w_img)
            y2 = min(y + h, h_img)

            if x2 > x and y2 > y:
                crop = image[y:y2, x:x2].copy()
                crops.append(crop)

        return crops
