"""PowerPoint (.pptx) exporter for cropped UI elements."""

import io
import math
import os

import cv2
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor


# Predefined slide sizes in EMU (English Metric Units)
SLIDE_SIZES = {
    '16:9': (Inches(13.333), Inches(7.5)),
    '4:3': (Inches(10), Inches(7.5)),
    'A4': (Inches(11.69), Inches(8.27)),
}

# Layout modes
LAYOUT_ONE_PER_SLIDE = 'one_per_slide'
LAYOUT_GRID = 'grid'
LAYOUT_FREEFORM = 'freeform'


def _numpy_to_png_bytes(image: np.ndarray) -> bytes:
    """Convert an OpenCV image (BGR or BGRA) to PNG bytes."""
    if image.ndim == 3 and image.shape[2] == 4:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA))
    elif image.ndim == 3 and image.shape[2] == 3:
        pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    else:
        pil_image = Image.fromarray(image)
    buf = io.BytesIO()
    pil_image.save(buf, format='PNG')
    return buf.getvalue()


def _fit_image_in_box(img_w, img_h, box_w, box_h):
    """Return (width, height) that fits img into box while preserving aspect ratio."""
    scale = min(box_w / img_w, box_h / img_h)
    return int(img_w * scale), int(img_h * scale)


class PptxExporter:
    """Generate PowerPoint presentations from cropped UI element images."""

    def export(
        self,
        images: list[np.ndarray],
        labels: list[str] | None = None,
        layout: str = LAYOUT_ONE_PER_SLIDE,
        slide_size: str = '16:9',
        title: str = '',
        include_title_slide: bool = True,
        grid_cols: int = 0,
        bg_color: str = '#FFFFFF',
        margin_inches: float = 0.5,
        original_image: np.ndarray | None = None,
        original_positions: list[dict] | None = None,
    ) -> bytes:
        """Create a PPTX file and return its bytes.

        Args:
            images: List of cropped element images (OpenCV BGRA/BGR).
            labels: Optional label for each image (e.g. "#1", "Button").
            layout: 'one_per_slide', 'grid', or 'freeform'.
            slide_size: '16:9', '4:3', or 'A4'.
            title: Presentation title (used on title slide).
            include_title_slide: Whether to add a title slide.
            grid_cols: Number of columns for grid layout (0 = auto).
            bg_color: Hex background color for slides.
            margin_inches: Margin around content in inches.
            original_image: Original source image for freeform layout reference.
            original_positions: List of {x, y, w, h} dicts for freeform placement.

        Returns:
            bytes of the generated .pptx file.
        """
        prs = Presentation()

        # Set slide size
        sw, sh = SLIDE_SIZES.get(slide_size, SLIDE_SIZES['16:9'])
        prs.slide_width = sw
        prs.slide_height = sh

        slide_w_emu = int(sw)
        slide_h_emu = int(sh)

        if labels is None:
            labels = [f'Element {i + 1}' for i in range(len(images))]

        # Parse background color
        bg_r, bg_g, bg_b = self._parse_hex_color(bg_color)

        # Title slide
        if include_title_slide:
            self._add_title_slide(
                prs, title or 'UI Elements Export',
                f'{len(images)} element(s) extracted',
                bg_r, bg_g, bg_b,
            )

        margin_emu = Inches(margin_inches)

        if layout == LAYOUT_ONE_PER_SLIDE:
            self._layout_one_per_slide(
                prs, images, labels, slide_w_emu, slide_h_emu,
                margin_emu, bg_r, bg_g, bg_b,
            )
        elif layout == LAYOUT_GRID:
            self._layout_grid(
                prs, images, labels, slide_w_emu, slide_h_emu,
                margin_emu, grid_cols, bg_r, bg_g, bg_b,
            )
        elif layout == LAYOUT_FREEFORM:
            self._layout_freeform(
                prs, images, labels, slide_w_emu, slide_h_emu,
                margin_emu, bg_r, bg_g, bg_b,
                original_image, original_positions,
            )

        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue()

    # ----- Layout implementations -----

    def _add_title_slide(self, prs, title, subtitle, bg_r, bg_g, bg_b):
        slide_layout = prs.slide_layouts[6]  # blank
        slide = prs.slides.add_slide(slide_layout)

        bg = slide.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(bg_r, bg_g, bg_b)

        sw = int(prs.slide_width)
        sh = int(prs.slide_height)

        # Title
        txBox = slide.shapes.add_textbox(
            Inches(1), Emu(sh // 2 - Inches(1)),
            Emu(sw - Inches(2)), Inches(1),
        )
        tf = txBox.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(36)
        p.font.bold = True
        p.font.color.rgb = self._contrast_color(bg_r, bg_g, bg_b)
        p.alignment = PP_ALIGN.CENTER

        # Subtitle
        txBox2 = slide.shapes.add_textbox(
            Inches(1), Emu(sh // 2 + Inches(0.2)),
            Emu(sw - Inches(2)), Inches(0.6),
        )
        tf2 = txBox2.text_frame
        tf2.word_wrap = True
        p2 = tf2.paragraphs[0]
        p2.text = subtitle
        p2.font.size = Pt(18)
        p2.font.color.rgb = RGBColor(150, 150, 150)
        p2.alignment = PP_ALIGN.CENTER

    def _layout_one_per_slide(
        self, prs, images, labels, sw, sh, margin, bg_r, bg_g, bg_b,
    ):
        label_height = Inches(0.5)
        content_w = sw - 2 * margin
        content_h = sh - 2 * margin - label_height

        for img, label in zip(images, labels):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            self._set_slide_bg(slide, bg_r, bg_g, bg_b)

            h, w = img.shape[:2]
            fit_w, fit_h = _fit_image_in_box(w, h, content_w, content_h)

            left = margin + (content_w - fit_w) // 2
            top = margin

            png_bytes = _numpy_to_png_bytes(img)
            stream = io.BytesIO(png_bytes)
            slide.shapes.add_picture(stream, Emu(left), Emu(top), Emu(fit_w), Emu(fit_h))

            # Label below image
            txBox = slide.shapes.add_textbox(
                Emu(margin), Emu(sh - margin - label_height),
                Emu(content_w), label_height,
            )
            tf = txBox.text_frame
            p = tf.paragraphs[0]
            p.text = label
            p.font.size = Pt(14)
            p.font.color.rgb = self._contrast_color(bg_r, bg_g, bg_b)
            p.alignment = PP_ALIGN.CENTER

    def _layout_grid(
        self, prs, images, labels, sw, sh, margin, grid_cols, bg_r, bg_g, bg_b,
    ):
        n = len(images)
        if n == 0:
            return

        if grid_cols <= 0:
            grid_cols = math.ceil(math.sqrt(n))

        grid_rows = math.ceil(n / grid_cols)
        gap = Inches(0.3)

        content_w = sw - 2 * margin
        content_h = sh - 2 * margin

        cell_w = (content_w - gap * (grid_cols - 1)) // grid_cols
        cell_h = (content_h - gap * (grid_rows - 1)) // grid_rows

        label_h = Inches(0.35)
        img_area_h = cell_h - label_h

        # Split into pages if needed (max one page for grid layout)
        items_per_page = grid_cols * grid_rows
        pages = [images[i:i + items_per_page] for i in range(0, n, items_per_page)]
        label_pages = [labels[i:i + items_per_page] for i in range(0, n, items_per_page)]

        for page_imgs, page_labels in zip(pages, label_pages):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            self._set_slide_bg(slide, bg_r, bg_g, bg_b)

            for idx, (img, label) in enumerate(zip(page_imgs, page_labels)):
                row = idx // grid_cols
                col = idx % grid_cols

                cell_left = margin + col * (cell_w + gap)
                cell_top = margin + row * (cell_h + gap)

                h, w = img.shape[:2]
                fit_w, fit_h = _fit_image_in_box(w, h, cell_w, img_area_h)

                img_left = cell_left + (cell_w - fit_w) // 2
                img_top = cell_top + (img_area_h - fit_h) // 2

                png_bytes = _numpy_to_png_bytes(img)
                stream = io.BytesIO(png_bytes)
                slide.shapes.add_picture(
                    stream, Emu(img_left), Emu(img_top), Emu(fit_w), Emu(fit_h),
                )

                # Label under the image
                txBox = slide.shapes.add_textbox(
                    Emu(cell_left), Emu(cell_top + img_area_h),
                    Emu(cell_w), label_h,
                )
                tf = txBox.text_frame
                p = tf.paragraphs[0]
                p.text = label
                p.font.size = Pt(10)
                p.font.color.rgb = self._contrast_color(bg_r, bg_g, bg_b)
                p.alignment = PP_ALIGN.CENTER

    def _layout_freeform(
        self, prs, images, labels, sw, sh, margin, bg_r, bg_g, bg_b,
        original_image, original_positions,
    ):
        """Place elements on slide matching their original positions on the source image."""
        if not original_positions or len(original_positions) != len(images):
            # Fall back to one_per_slide if positions not available
            self._layout_one_per_slide(
                prs, images, labels, sw, sh, margin, bg_r, bg_g, bg_b,
            )
            return

        slide = prs.slides.add_slide(prs.slide_layouts[6])
        self._set_slide_bg(slide, bg_r, bg_g, bg_b)

        # Determine the bounding box of all elements to scale into the slide
        content_w = sw - 2 * margin
        content_h = sh - 2 * margin

        if original_image is not None:
            src_h, src_w = original_image.shape[:2]
        else:
            # Estimate from positions
            src_w = max(p['x'] + p['w'] for p in original_positions)
            src_h = max(p['y'] + p['h'] for p in original_positions)

        scale = min(content_w / src_w, content_h / src_h)
        offset_x = margin + (content_w - src_w * scale) // 2
        offset_y = margin + (content_h - src_h * scale) // 2

        for img, label, pos in zip(images, labels, original_positions):
            left = offset_x + pos['x'] * scale
            top = offset_y + pos['y'] * scale
            w = pos['w'] * scale
            h = pos['h'] * scale

            png_bytes = _numpy_to_png_bytes(img)
            stream = io.BytesIO(png_bytes)
            slide.shapes.add_picture(
                stream, Emu(int(left)), Emu(int(top)), Emu(int(w)), Emu(int(h)),
            )

    # ----- Helpers -----

    @staticmethod
    def _set_slide_bg(slide, r, g, b):
        bg = slide.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(r, g, b)

    @staticmethod
    def _parse_hex_color(hex_str: str) -> tuple[int, int, int]:
        hex_str = hex_str.lstrip('#')
        if len(hex_str) == 3:
            hex_str = ''.join(c * 2 for c in hex_str)
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        return r, g, b

    @staticmethod
    def _contrast_color(r, g, b) -> RGBColor:
        """Return black or white text color based on background luminance."""
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        if luminance > 128:
            return RGBColor(50, 50, 50)
        return RGBColor(230, 230, 230)
