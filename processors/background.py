import cv2
import numpy as np
from PIL import Image
import io


class BackgroundRemover:
    """Background removal using rembg (AI-based) or OpenCV (lightweight)."""

    def __init__(self):
        self._rembg_session = None

    def _get_rembg_session(self):
        if self._rembg_session is None:
            try:
                from rembg import new_session
                self._rembg_session = new_session("u2net")
            except ImportError:
                self._rembg_session = False
        return self._rembg_session

    @property
    def rembg_available(self) -> bool:
        session = self._get_rembg_session()
        return session is not False

    def remove_background_ai(self, image: np.ndarray, threshold: int = 128) -> np.ndarray:
        """Remove background using rembg AI model.

        Args:
            image: BGRA numpy array
            threshold: Alpha threshold (0-255). Lower = more aggressive removal.

        Returns:
            BGRA image with transparent background.
        """
        from rembg import remove

        rgb = cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
        pil_in = Image.fromarray(rgb)

        buf_in = io.BytesIO()
        pil_in.save(buf_in, format='PNG')
        buf_in.seek(0)

        session = self._get_rembg_session()
        kwargs = {}
        if session and session is not False:
            kwargs['session'] = session

        result_bytes = remove(
            buf_in.getvalue(),
            alpha_matting=True,
            alpha_matting_foreground_threshold=threshold,
            alpha_matting_background_threshold=max(10, threshold - 100),
            **kwargs,
        )

        pil_out = Image.open(io.BytesIO(result_bytes)).convert('RGBA')
        return cv2.cvtColor(np.array(pil_out), cv2.COLOR_RGBA2BGRA)

    def remove_background_opencv(self, image: np.ndarray, threshold: int = 128) -> np.ndarray:
        """Remove background using OpenCV GrabCut + color analysis.

        Args:
            image: BGRA numpy array
            threshold: Sensitivity (0-255). Lower = more aggressive.

        Returns:
            BGRA image with transparent background.
        """
        bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        h, w = bgr.shape[:2]

        if self._is_checkerboard(bgr):
            return self._remove_checkerboard_bg(image)

        mask = np.zeros((h, w), np.uint8)
        bg_model = np.zeros((1, 65), np.float64)
        fg_model = np.zeros((1, 65), np.float64)

        margin = max(5, min(h, w) // 20)
        rect = (margin, margin, w - 2 * margin, h - 2 * margin)

        cv2.grabCut(bgr, mask, rect, bg_model, fg_model, 5, cv2.GC_INIT_WITH_RECT)

        fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

        sensitivity = 255 - threshold
        if sensitivity > 0:
            kernel_size = max(3, sensitivity // 25 * 2 + 1)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
            fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)
            fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)

        fg_mask = cv2.GaussianBlur(fg_mask, (3, 3), 0)

        result = image.copy()
        result[:, :, 3] = fg_mask
        return result

    def _is_checkerboard(self, bgr: np.ndarray, block_size: int = 16) -> bool:
        """Detect if the image has a checkerboard transparency pattern."""
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        sample_h = min(block_size * 4, h)
        sample_w = min(block_size * 4, w)
        sample = gray[:sample_h, :sample_w]

        unique_vals = np.unique(sample)
        if len(unique_vals) != 2:
            return False

        v1, v2 = unique_vals
        if abs(int(v1) - int(v2)) < 10:
            return False

        for y in range(0, sample_h - block_size, block_size):
            for x in range(0, sample_w - block_size, block_size):
                block = sample[y:y + block_size, x:x + block_size]
                block_unique = np.unique(block)
                if len(block_unique) > 1:
                    return False

        return True

    def _remove_checkerboard_bg(self, image: np.ndarray) -> np.ndarray:
        """Remove checkerboard (transparency indicator) background."""
        bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        unique_vals = np.unique(gray)
        if len(unique_vals) >= 2:
            bg_colors = sorted(unique_vals)[:2]
            mask = np.ones(gray.shape, dtype=np.uint8) * 255
            for val in bg_colors:
                mask[gray == val] = 0

            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

            result = image.copy()
            result[:, :, 3] = mask
            return result

        return image

    def remove_background(self, image: np.ndarray, method: str = 'opencv',
                          threshold: int = 128) -> np.ndarray:
        """Remove background from image.

        Args:
            image: BGRA numpy array
            method: 'ai' for rembg, 'opencv' for GrabCut
            threshold: Sensitivity 0-255

        Returns:
            BGRA image with transparent background.
        """
        if method == 'ai' and self.rembg_available:
            return self.remove_background_ai(image, threshold)
        return self.remove_background_opencv(image, threshold)
