import os
import uuid
import zipfile
import io
import json

from flask import (
    Flask, render_template, request, jsonify, send_file, send_from_directory,
)
import cv2
import numpy as np

from processors.utils import load_image, save_image, encode_image_to_base64
from processors.background import BackgroundRemover
from processors.cropper import ElementCropper
from processors.text_remover import TextRemover
from processors.pptx_exporter import PptxExporter

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads')
OUTPUT_DIR = os.path.join(BASE_DIR, 'outputs')
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'tiff'}

bg_remover = BackgroundRemover()
cropper = ElementCropper()
text_remover = TextRemover()
pptx_exporter = PptxExporter()

# In-memory store for uploaded images: session_id -> {filename, path, ...}
sessions: dict[str, dict] = {}


def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_session(session_id: str) -> dict | None:
    return sessions.get(session_id)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload():
    """Upload one or more images. Returns session IDs and thumbnails."""
    files = request.files.getlist('files')
    if not files:
        return jsonify({'error': 'No files uploaded'}), 400

    results = []
    for f in files:
        if not f or not allowed_file(f.filename):
            continue

        session_id = uuid.uuid4().hex[:12]
        ext = f.filename.rsplit('.', 1)[1].lower()
        safe_name = f'{session_id}.{ext}'
        filepath = os.path.join(UPLOAD_DIR, safe_name)
        f.save(filepath)

        image = load_image(filepath)
        h, w = image.shape[:2]

        max_thumb = 800
        if max(h, w) > max_thumb:
            scale = max_thumb / max(h, w)
            thumb = cv2.resize(image, (int(w * scale), int(h * scale)))
        else:
            thumb = image

        sessions[session_id] = {
            'filename': f.filename,
            'safe_name': safe_name,
            'path': filepath,
            'width': w,
            'height': h,
        }

        results.append({
            'session_id': session_id,
            'filename': f.filename,
            'width': w,
            'height': h,
            'thumbnail': encode_image_to_base64(thumb),
        })

    if not results:
        return jsonify({'error': 'No valid image files'}), 400

    return jsonify({'images': results})


@app.route('/detect-elements')
def detect_elements():
    """Auto-detect UI element bounding boxes."""
    session_id = request.args.get('session_id')
    min_size = int(request.args.get('min_size', 50))
    padding = int(request.args.get('padding', 10))

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    image = load_image(sess['path'])
    elements = cropper.detect_elements(image, min_size=min_size, padding=padding)

    return jsonify({'elements': elements, 'session_id': session_id})


@app.route('/detect-text')
def detect_text():
    """Detect text regions using OCR."""
    session_id = request.args.get('session_id')
    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    if not text_remover.available:
        return jsonify({'error': 'easyocr is not installed'}), 500

    image = load_image(sess['path'])
    regions = text_remover.detect_text(image)

    return jsonify({'text_regions': regions, 'session_id': session_id})


@app.route('/remove-background', methods=['POST'])
def remove_background():
    """Remove background from an uploaded image."""
    data = request.get_json()
    session_id = data.get('session_id')
    method = data.get('method', 'opencv')  # 'opencv' or 'ai'
    threshold = int(data.get('threshold', 128))

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    image = load_image(sess['path'])
    result = bg_remover.remove_background(image, method=method, threshold=threshold)

    result_name = f'{session_id}_nobg.png'
    result_path = os.path.join(OUTPUT_DIR, result_name)
    save_image(result, result_path)

    sess['processed_path'] = result_path

    return jsonify({
        'session_id': session_id,
        'preview': encode_image_to_base64(result),
        'download': f'/download/{result_name}',
    })


@app.route('/remove-text', methods=['POST'])
def remove_text():
    """Remove selected text regions via inpainting."""
    data = request.get_json()
    session_id = data.get('session_id')
    regions = data.get('regions', [])
    method = data.get('method', 'telea')
    radius = int(data.get('radius', 7))

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    source_path = sess.get('processed_path', sess['path'])
    image = load_image(source_path)
    result = text_remover.remove_text(image, regions, method=method, radius=radius)

    result_name = f'{session_id}_notxt.png'
    result_path = os.path.join(OUTPUT_DIR, result_name)
    save_image(result, result_path)

    sess['processed_path'] = result_path

    return jsonify({
        'session_id': session_id,
        'preview': encode_image_to_base64(result),
        'download': f'/download/{result_name}',
    })


@app.route('/crop-elements', methods=['POST'])
def crop_elements():
    """Crop selected element regions and save as individual PNGs."""
    data = request.get_json()
    session_id = data.get('session_id')
    elements = data.get('elements', [])

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    source_path = sess.get('processed_path', sess['path'])
    image = load_image(source_path)

    crops = cropper.crop_elements(image, elements)

    base_name = os.path.splitext(sess['filename'])[0]
    crop_results = []
    crop_files = []

    for i, crop_img in enumerate(crops, 1):
        fname = f'{session_id}_element_{i}.png'
        fpath = os.path.join(OUTPUT_DIR, fname)
        save_image(crop_img, fpath)
        crop_files.append(fpath)

        crop_results.append({
            'id': i,
            'filename': f'{base_name}_element_{i}.png',
            'preview': encode_image_to_base64(crop_img),
            'download': f'/download/{fname}',
            'width': crop_img.shape[1],
            'height': crop_img.shape[0],
        })

    sess['crop_files'] = crop_files

    return jsonify({
        'session_id': session_id,
        'crops': crop_results,
    })


@app.route('/process', methods=['POST'])
def process():
    """Run the full pipeline: bg removal -> text removal -> crop."""
    data = request.get_json()
    session_id = data.get('session_id')
    settings = data.get('settings', {})
    elements = data.get('elements', [])
    text_regions = data.get('text_regions', [])

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    image = load_image(sess['path'])

    # Step 1: Background removal
    if settings.get('remove_bg', False):
        bg_method = settings.get('bg_method', 'opencv')
        bg_threshold = int(settings.get('bg_threshold', 128))
        image = bg_remover.remove_background(image, method=bg_method, threshold=bg_threshold)

        result_name = f'{session_id}_nobg.png'
        save_image(image, os.path.join(OUTPUT_DIR, result_name))

    # Step 2: Text removal
    selected_text = [r for r in text_regions if r.get('selected', False)]
    if settings.get('remove_text', False) and selected_text:
        txt_method = settings.get('text_method', 'telea')
        txt_radius = int(settings.get('text_radius', 7))
        image = text_remover.remove_text(image, selected_text,
                                         method=txt_method, radius=txt_radius)

        result_name = f'{session_id}_notxt.png'
        save_image(image, os.path.join(OUTPUT_DIR, result_name))

    # Step 3: Crop elements
    selected_elems = [e for e in elements if e.get('selected', True)]
    base_name = os.path.splitext(sess['filename'])[0]
    crop_results = []
    crop_files = []

    if selected_elems:
        crops = cropper.crop_elements(image, selected_elems)
        for i, crop_img in enumerate(crops, 1):
            fname = f'{session_id}_element_{i}.png'
            fpath = os.path.join(OUTPUT_DIR, fname)
            save_image(crop_img, fpath)
            crop_files.append(fpath)

            crop_results.append({
                'id': i,
                'filename': f'{base_name}_element_{i}.png',
                'preview': encode_image_to_base64(crop_img),
                'download': f'/download/{fname}',
                'width': crop_img.shape[1],
                'height': crop_img.shape[0],
            })
    else:
        # No elements selected: save the full processed image
        fname = f'{session_id}_processed.png'
        fpath = os.path.join(OUTPUT_DIR, fname)
        save_image(image, fpath)
        crop_files.append(fpath)
        crop_results.append({
            'id': 1,
            'filename': f'{base_name}_processed.png',
            'preview': encode_image_to_base64(image),
            'download': f'/download/{fname}',
            'width': image.shape[1],
            'height': image.shape[0],
        })

    sess['processed_path'] = os.path.join(OUTPUT_DIR, f'{session_id}_processed.png')
    sess['crop_files'] = crop_files

    processed_preview = encode_image_to_base64(image)

    return jsonify({
        'session_id': session_id,
        'processed_preview': processed_preview,
        'crops': crop_results,
    })


@app.route('/export-pptx', methods=['POST'])
def export_pptx():
    """Export cropped elements to a PowerPoint (.pptx) file."""
    data = request.get_json()
    session_id = data.get('session_id')
    layout = data.get('layout', 'one_per_slide')
    slide_size = data.get('slide_size', '16:9')
    title = data.get('title', '')
    include_title_slide = data.get('include_title_slide', True)
    grid_cols = int(data.get('grid_cols', 0))
    bg_color = data.get('bg_color', '#FFFFFF')
    margin = float(data.get('margin', 0.5))

    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404

    if 'crop_files' not in sess or not sess['crop_files']:
        return jsonify({'error': 'No cropped elements found. Process the image first.'}), 400

    # Load cropped images
    images = []
    labels = []
    for i, fpath in enumerate(sess['crop_files'], 1):
        if os.path.exists(fpath):
            images.append(load_image(fpath))
            labels.append(f'Element {i}')

    if not images:
        return jsonify({'error': 'No crop files available'}), 400

    # Collect original positions for freeform layout
    original_positions = None
    original_image = None
    elements = data.get('elements', [])
    if layout == 'freeform' and elements:
        original_positions = [
            {'x': e['x'], 'y': e['y'], 'w': e['w'], 'h': e['h']}
            for e in elements
        ]
        original_image = load_image(sess['path'])

    pptx_bytes = pptx_exporter.export(
        images=images,
        labels=labels,
        layout=layout,
        slide_size=slide_size,
        title=title or sess.get('filename', 'UI Elements'),
        include_title_slide=include_title_slide,
        grid_cols=grid_cols,
        bg_color=bg_color,
        margin_inches=margin,
        original_image=original_image,
        original_positions=original_positions,
    )

    base_name = os.path.splitext(sess['filename'])[0]
    download_name = f'{base_name}_elements.pptx'

    return send_file(
        io.BytesIO(pptx_bytes),
        mimetype='application/vnd.openxmlformats-officedocument.presentationml.presentation',
        as_attachment=True,
        download_name=download_name,
    )


@app.route('/download/<filename>')
def download_file(filename):
    """Download a single output file."""
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)


@app.route('/download-all')
def download_all():
    """Download all output files for a session (or all) as a ZIP."""
    session_id = request.args.get('session_id')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        if session_id:
            sess = get_session(session_id)
            if sess and 'crop_files' in sess:
                base_name = os.path.splitext(sess['filename'])[0]
                for i, fpath in enumerate(sess['crop_files'], 1):
                    if os.path.exists(fpath):
                        arcname = f'{base_name}_element_{i}.png'
                        zf.write(fpath, arcname)
        else:
            for sid, sess in sessions.items():
                if 'crop_files' in sess:
                    base_name = os.path.splitext(sess['filename'])[0]
                    for i, fpath in enumerate(sess['crop_files'], 1):
                        if os.path.exists(fpath):
                            arcname = f'{base_name}_element_{i}.png'
                            zf.write(fpath, arcname)

    buf.seek(0)
    return send_file(buf, mimetype='application/zip',
                     as_attachment=True, download_name='extracted_elements.zip')


@app.route('/image/<session_id>')
def serve_image(session_id):
    """Serve the original uploaded image."""
    sess = get_session(session_id)
    if not sess:
        return jsonify({'error': 'Session not found'}), 404
    return send_from_directory(UPLOAD_DIR, sess['safe_name'])


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
