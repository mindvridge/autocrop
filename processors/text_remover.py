import cv2
import numpy as np


class TextRemover:
    """Detect text regions via OCR and remove them using inpainting."""

    def __init__(self):
        self._reader = None

    def _get_reader(self):
        if self._reader is None:
            try:
                import easyocr
                self._reader = easyocr.Reader(
                    ['ko', 'en', 'ch_sim'],
                    gpu=False,
                    verbose=False,
                )
            except ImportError:
                self._reader = False
        return self._reader

    @property
    def available(self) -> bool:
        reader = self._get_reader()
        return reader is not False

    def detect_text(self, image: np.ndarray) -> list[dict]:
        """Detect text regions in the image using EasyOCR.

        Args:
            image: BGRA numpy array

        Returns:
            List of dicts: id, x, y, w, h, text, confidence, selected
        """
        reader = self._get_reader()
        if not reader:
            return []

        if image.shape[2] == 4:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
        else:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        results = reader.readtext(rgb)

        text_regions = []
        for i, (bbox, text, confidence) in enumerate(results):
            pts = np.array(bbox, dtype=np.int32)
            x = int(pts[:, 0].min())
            y = int(pts[:, 1].min())
            x2 = int(pts[:, 0].max())
            y2 = int(pts[:, 1].max())

            text_regions.append({
                'id': i + 1,
                'x': x,
                'y': y,
                'w': x2 - x,
                'h': y2 - y,
                'text': text,
                'confidence': round(float(confidence), 3),
                'selected': True,
            })

        return text_regions

    def remove_text(self, image: np.ndarray, regions: list[dict],
                    method: str = 'telea', radius: int = 7) -> np.ndarray:
        """Remove selected text regions using inpainting.

        Args:
            image: BGRA numpy array
            regions: List of region dicts with x, y, w, h, selected
            method: 'telea' or 'ns' (Navier-Stokes)
            radius: Inpainting radius in pixels

        Returns:
            BGRA image with text regions inpainted.
        """
        has_alpha = image.shape[2] == 4
        if has_alpha:
            bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
            alpha = image[:, :, 3].copy()
        else:
            bgr = image.copy()
            alpha = None

        h, w = bgr.shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)

        for region in regions:
            if not region.get('selected', True):
                continue

            x = max(0, int(region['x']))
            y = max(0, int(region['y']))
            rw = int(region['w'])
            rh = int(region['h'])
            x2 = min(x + rw, w)
            y2 = min(y + rh, h)

            mask[y:y2, x:x2] = 255

        expand_px = max(2, radius // 2)
        kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (expand_px * 2 + 1, expand_px * 2 + 1)
        )
        mask = cv2.dilate(mask, kernel, iterations=1)

        if method == 'ns':
            flags = cv2.INPAINT_NS
        else:
            flags = cv2.INPAINT_TELEA

        inpainted = cv2.inpaint(bgr, mask, radius, flags)

        if has_alpha:
            result = cv2.cvtColor(inpainted, cv2.COLOR_BGR2BGRA)
            result[:, :, 3] = alpha
            return result

        return cv2.cvtColor(inpainted, cv2.COLOR_BGR2BGRA)
