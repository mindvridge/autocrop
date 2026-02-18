/**
 * UI Image Extractor & Cleaner - Frontend Logic
 */
(function () {
    'use strict';

    // ===== State =====
    const state = {
        images: [],          // uploaded image info list
        activeIndex: -1,     // currently selected image index
        elements: [],        // detected UI element bounding boxes
        textRegions: [],     // detected text regions
        zoom: 1,
        panX: 0,
        panY: 0,
        mode: 'select',      // 'select' or 'draw'
        dragging: null,       // {type, index, ...}
        drawStart: null,
        processedPreview: null,
    };

    // Box colors for bounding boxes
    const BOX_COLORS = [
        '#6c72ff', '#ff6b83', '#2dd4a8', '#ffb347',
        '#47d1ff', '#ff47b2', '#7dff47', '#ff4747',
        '#c084fc', '#fbbf24',
    ];

    // ===== DOM References =====
    const $ = (sel) => document.querySelector(sel);
    const $$ = (sel) => document.querySelectorAll(sel);

    const dropZone = $('#drop-zone');
    const fileInput = $('#file-input');
    const imageListSection = $('#image-list-section');
    const imageList = $('#image-list');
    const workspace = $('#workspace');
    const canvasOriginal = $('#canvas-original');
    const ctxOriginal = canvasOriginal.getContext('2d');
    const canvasProcessed = $('#canvas-processed');
    const ctxProcessed = canvasProcessed.getContext('2d');
    const noPreview = $('#no-preview');
    const originalInfo = $('#original-info');

    const btnZoomIn = $('#btn-zoom-in');
    const btnZoomOut = $('#btn-zoom-out');
    const btnZoomFit = $('#btn-zoom-fit');
    const btnModeSelect = $('#btn-mode-select');
    const btnModeDraw = $('#btn-mode-draw');

    const chkBgRemove = $('#chk-bg-remove');
    const bgMethod = $('#bg-method');
    const bgThreshold = $('#bg-threshold');
    const bgThresholdVal = $('#bg-threshold-val');

    const chkAutoDetect = $('#chk-auto-detect');
    const cropMinSize = $('#crop-min-size');
    const cropPadding = $('#crop-padding');
    const btnDetect = $('#btn-detect');

    const chkTextRemove = $('#chk-text-remove');
    const textMethod = $('#text-method');
    const textRadius = $('#text-radius');
    const textRadiusVal = $('#text-radius-val');
    const btnDetectText = $('#btn-detect-text');
    const textControls = $('#text-controls');
    const btnSelectAllText = $('#btn-select-all-text');
    const btnDeselectAllText = $('#btn-deselect-all-text');

    const btnProcess = $('#btn-process');
    const btnDownloadAll = $('#btn-download-all');
    const btnExportPptx = $('#btn-export-pptx');
    const btnReset = $('#btn-reset');

    const progressBar = $('#progress-bar');
    const progressFill = $('#progress-fill');
    const progressText = $('#progress-text');

    const gallerySection = $('#gallery-section');
    const gallery = $('#gallery');

    // ===== Image object for canvas =====
    let originalImage = null;  // HTMLImageElement

    // ===== Utility =====
    function showProgress(text, pct) {
        progressBar.classList.remove('hidden');
        progressText.textContent = text;
        progressFill.style.width = pct + '%';
    }

    function hideProgress() {
        progressBar.classList.add('hidden');
    }

    async function apiFetch(url, options = {}) {
        const resp = await fetch(url, options);
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({ error: 'Request failed' }));
            throw new Error(err.error || 'Request failed');
        }
        return resp.json();
    }

    // ===== Upload =====
    dropZone.addEventListener('click', () => fileInput.click());

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('drag-over');
    });

    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('drag-over');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        if (e.dataTransfer.files.length) {
            handleFiles(e.dataTransfer.files);
        }
    });

    fileInput.addEventListener('change', () => {
        if (fileInput.files.length) {
            handleFiles(fileInput.files);
        }
    });

    async function handleFiles(files) {
        const formData = new FormData();
        for (const f of files) {
            formData.append('files', f);
        }

        showProgress('Uploading...', 20);

        try {
            const data = await apiFetch('/upload', {
                method: 'POST',
                body: formData,
            });

            state.images = state.images.concat(data.images);
            renderImageList();
            if (state.activeIndex < 0) {
                selectImage(0);
            }

            showProgress('Upload complete', 100);
            setTimeout(hideProgress, 1000);
        } catch (err) {
            alert('Upload failed: ' + err.message);
            hideProgress();
        }
    }

    function renderImageList() {
        imageListSection.classList.remove('hidden');
        imageList.innerHTML = '';

        state.images.forEach((img, idx) => {
            const card = document.createElement('div');
            card.className = 'thumb-card' + (idx === state.activeIndex ? ' active' : '');
            card.innerHTML = `
                <img src="data:image/png;base64,${img.thumbnail}" alt="${img.filename}">
                <div class="name">${img.filename}</div>
            `;
            card.addEventListener('click', () => selectImage(idx));
            imageList.appendChild(card);
        });
    }

    function selectImage(idx) {
        state.activeIndex = idx;
        state.elements = [];
        state.textRegions = [];
        state.processedPreview = null;
        state.zoom = 1;
        state.panX = 0;
        state.panY = 0;

        renderImageList();
        workspace.classList.remove('hidden');
        gallerySection.classList.add('hidden');
        noPreview.classList.remove('hidden');
        btnDownloadAll.disabled = true;
        btnExportPptx.disabled = true;

        const img = state.images[idx];
        originalInfo.textContent = `${img.width} x ${img.height}`;

        originalImage = new Image();
        originalImage.onload = () => {
            fitZoom();
            drawOriginal();
        };
        originalImage.src = 'data:image/png;base64,' + img.thumbnail;

        ctxProcessed.clearRect(0, 0, canvasProcessed.width, canvasProcessed.height);
    }

    // ===== Canvas Drawing =====
    function fitZoom() {
        if (!originalImage) return;
        const container = $('#original-container');
        const cw = container.clientWidth;
        const ch = container.clientHeight;
        const sx = cw / originalImage.naturalWidth;
        const sy = ch / originalImage.naturalHeight;
        state.zoom = Math.min(sx, sy, 1) * 0.95;
        state.panX = (cw - originalImage.naturalWidth * state.zoom) / 2;
        state.panY = (ch - originalImage.naturalHeight * state.zoom) / 2;
    }

    function drawOriginal() {
        if (!originalImage) return;
        const container = $('#original-container');
        const cw = container.clientWidth;
        const ch = container.clientHeight;
        canvasOriginal.width = cw;
        canvasOriginal.height = ch;

        ctxOriginal.clearRect(0, 0, cw, ch);
        ctxOriginal.save();
        ctxOriginal.translate(state.panX, state.panY);
        ctxOriginal.scale(state.zoom, state.zoom);

        ctxOriginal.drawImage(originalImage, 0, 0);

        // Draw element bounding boxes
        state.elements.forEach((elem, i) => {
            const color = BOX_COLORS[i % BOX_COLORS.length];
            ctxOriginal.strokeStyle = color;
            ctxOriginal.lineWidth = 2 / state.zoom;

            if (elem.selected) {
                ctxOriginal.fillStyle = color + '22';
                ctxOriginal.fillRect(elem.x, elem.y, elem.w, elem.h);
            }

            ctxOriginal.setLineDash(elem.selected ? [] : [4 / state.zoom, 4 / state.zoom]);
            ctxOriginal.strokeRect(elem.x, elem.y, elem.w, elem.h);
            ctxOriginal.setLineDash([]);

            // Label
            const labelSize = Math.max(12, 14 / state.zoom);
            ctxOriginal.font = `bold ${labelSize}px sans-serif`;
            ctxOriginal.fillStyle = color;
            ctxOriginal.fillText(`#${elem.id}`, elem.x + 2 / state.zoom, elem.y - 4 / state.zoom);

            // Resize handles (small squares at corners)
            if (elem.selected) {
                const hs = 6 / state.zoom;
                ctxOriginal.fillStyle = color;
                const corners = [
                    [elem.x, elem.y],
                    [elem.x + elem.w, elem.y],
                    [elem.x, elem.y + elem.h],
                    [elem.x + elem.w, elem.y + elem.h],
                ];
                for (const [cx, cy] of corners) {
                    ctxOriginal.fillRect(cx - hs / 2, cy - hs / 2, hs, hs);
                }
            }
        });

        // Draw text regions
        state.textRegions.forEach((region) => {
            const color = region.selected ? '#ff4d6a' : '#ff4d6a55';
            ctxOriginal.strokeStyle = color;
            ctxOriginal.lineWidth = 2 / state.zoom;
            ctxOriginal.setLineDash([3 / state.zoom, 3 / state.zoom]);
            ctxOriginal.strokeRect(region.x, region.y, region.w, region.h);
            ctxOriginal.setLineDash([]);

            if (region.selected) {
                ctxOriginal.fillStyle = '#ff4d6a22';
                ctxOriginal.fillRect(region.x, region.y, region.w, region.h);
            }

            // Text label
            const tSize = Math.max(10, 11 / state.zoom);
            ctxOriginal.font = `${tSize}px sans-serif`;
            ctxOriginal.fillStyle = '#ff4d6a';
            const label = region.text.length > 15 ? region.text.slice(0, 15) + '...' : region.text;
            ctxOriginal.fillText(label, region.x, region.y - 2 / state.zoom);
        });

        ctxOriginal.restore();
    }

    function drawProcessed(b64) {
        noPreview.classList.add('hidden');
        const img = new Image();
        img.onload = () => {
            const container = $('#processed-container');
            const cw = container.clientWidth;
            const ch = container.clientHeight;
            canvasProcessed.width = cw;
            canvasProcessed.height = ch;

            const sx = cw / img.naturalWidth;
            const sy = ch / img.naturalHeight;
            const scale = Math.min(sx, sy, 1) * 0.95;
            const px = (cw - img.naturalWidth * scale) / 2;
            const py = (ch - img.naturalHeight * scale) / 2;

            ctxProcessed.clearRect(0, 0, cw, ch);
            ctxProcessed.save();
            ctxProcessed.translate(px, py);
            ctxProcessed.scale(scale, scale);
            ctxProcessed.drawImage(img, 0, 0);
            ctxProcessed.restore();
        };
        img.src = 'data:image/png;base64,' + b64;
    }

    // ===== Canvas Interaction =====
    function canvasToImage(cx, cy) {
        return {
            x: (cx - state.panX) / state.zoom,
            y: (cy - state.panY) / state.zoom,
        };
    }

    function getCanvasPos(e) {
        const rect = canvasOriginal.getBoundingClientRect();
        return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    }

    function hitTestElement(ix, iy) {
        for (let i = state.elements.length - 1; i >= 0; i--) {
            const el = state.elements[i];
            if (ix >= el.x && ix <= el.x + el.w && iy >= el.y && iy <= el.y + el.h) {
                return i;
            }
        }
        return -1;
    }

    function hitTestCorner(ix, iy, elemIdx) {
        const el = state.elements[elemIdx];
        const margin = 8 / state.zoom;
        const corners = [
            { name: 'tl', x: el.x, y: el.y },
            { name: 'tr', x: el.x + el.w, y: el.y },
            { name: 'bl', x: el.x, y: el.y + el.h },
            { name: 'br', x: el.x + el.w, y: el.y + el.h },
        ];
        for (const c of corners) {
            if (Math.abs(ix - c.x) < margin && Math.abs(iy - c.y) < margin) {
                return c.name;
            }
        }
        return null;
    }

    function hitTestTextRegion(ix, iy) {
        for (let i = state.textRegions.length - 1; i >= 0; i--) {
            const r = state.textRegions[i];
            if (ix >= r.x && ix <= r.x + r.w && iy >= r.y && iy <= r.y + r.h) {
                return i;
            }
        }
        return -1;
    }

    canvasOriginal.addEventListener('mousedown', (e) => {
        if (!originalImage) return;

        const pos = getCanvasPos(e);
        const ip = canvasToImage(pos.x, pos.y);

        if (e.button === 2) {
            // Right click: delete element
            const idx = hitTestElement(ip.x, ip.y);
            if (idx >= 0) {
                state.elements.splice(idx, 1);
                renumberElements();
                drawOriginal();
            }
            e.preventDefault();
            return;
        }

        if (state.mode === 'select') {
            // Check for corner resize
            const elemIdx = hitTestElement(ip.x, ip.y);
            if (elemIdx >= 0 && state.elements[elemIdx].selected) {
                const corner = hitTestCorner(ip.x, ip.y, elemIdx);
                if (corner) {
                    state.dragging = { type: 'resize', index: elemIdx, corner, startX: ip.x, startY: ip.y };
                    return;
                }
            }

            // Check text region click
            const textIdx = hitTestTextRegion(ip.x, ip.y);
            if (textIdx >= 0 && chkTextRemove.checked) {
                state.textRegions[textIdx].selected = !state.textRegions[textIdx].selected;
                drawOriginal();
                return;
            }

            // Check element click (toggle selection)
            if (elemIdx >= 0) {
                state.elements[elemIdx].selected = !state.elements[elemIdx].selected;
                drawOriginal();
                return;
            }
        }

        if (state.mode === 'draw') {
            state.drawStart = { x: ip.x, y: ip.y };
        }
    });

    canvasOriginal.addEventListener('mousemove', (e) => {
        if (!originalImage) return;

        const pos = getCanvasPos(e);
        const ip = canvasToImage(pos.x, pos.y);

        if (state.dragging && state.dragging.type === 'resize') {
            const d = state.dragging;
            const el = state.elements[d.index];
            const dx = ip.x - d.startX;
            const dy = ip.y - d.startY;

            if (d.corner.includes('l')) {
                el.x += dx;
                el.w -= dx;
            }
            if (d.corner.includes('r')) {
                el.w += dx;
            }
            if (d.corner.includes('t')) {
                el.y += dy;
                el.h -= dy;
            }
            if (d.corner.includes('b')) {
                el.h += dy;
            }

            d.startX = ip.x;
            d.startY = ip.y;
            drawOriginal();
            return;
        }

        if (state.drawStart) {
            drawOriginal();
            const sx = state.drawStart.x;
            const sy = state.drawStart.y;
            ctxOriginal.save();
            ctxOriginal.translate(state.panX, state.panY);
            ctxOriginal.scale(state.zoom, state.zoom);
            ctxOriginal.strokeStyle = '#6c72ff';
            ctxOriginal.lineWidth = 2 / state.zoom;
            ctxOriginal.setLineDash([4 / state.zoom, 4 / state.zoom]);
            ctxOriginal.strokeRect(sx, sy, ip.x - sx, ip.y - sy);
            ctxOriginal.restore();
        }
    });

    canvasOriginal.addEventListener('mouseup', (e) => {
        if (state.dragging) {
            state.dragging = null;
            drawOriginal();
            return;
        }

        if (state.drawStart) {
            const pos = getCanvasPos(e);
            const ip = canvasToImage(pos.x, pos.y);

            let x = Math.min(state.drawStart.x, ip.x);
            let y = Math.min(state.drawStart.y, ip.y);
            let w = Math.abs(ip.x - state.drawStart.x);
            let h = Math.abs(ip.y - state.drawStart.y);

            state.drawStart = null;

            if (w > 10 && h > 10) {
                state.elements.push({
                    id: state.elements.length + 1,
                    x: Math.round(x),
                    y: Math.round(y),
                    w: Math.round(w),
                    h: Math.round(h),
                    selected: true,
                });
                renumberElements();
            }
            drawOriginal();
        }
    });

    canvasOriginal.addEventListener('contextmenu', (e) => e.preventDefault());

    // Zoom with mouse wheel
    canvasOriginal.addEventListener('wheel', (e) => {
        e.preventDefault();
        const pos = getCanvasPos(e);
        const oldZoom = state.zoom;
        const factor = e.deltaY < 0 ? 1.1 : 0.9;
        state.zoom = Math.max(0.1, Math.min(10, state.zoom * factor));

        // Zoom towards cursor
        state.panX = pos.x - (pos.x - state.panX) * (state.zoom / oldZoom);
        state.panY = pos.y - (pos.y - state.panY) * (state.zoom / oldZoom);

        drawOriginal();
    });

    function renumberElements() {
        state.elements.forEach((el, i) => { el.id = i + 1; });
    }

    // ===== Toolbar =====
    btnZoomIn.addEventListener('click', () => {
        state.zoom = Math.min(10, state.zoom * 1.2);
        drawOriginal();
    });

    btnZoomOut.addEventListener('click', () => {
        state.zoom = Math.max(0.1, state.zoom / 1.2);
        drawOriginal();
    });

    btnZoomFit.addEventListener('click', () => {
        fitZoom();
        drawOriginal();
    });

    btnModeSelect.addEventListener('click', () => {
        state.mode = 'select';
        btnModeSelect.classList.add('active');
        btnModeDraw.classList.remove('active');
        canvasOriginal.style.cursor = 'default';
    });

    btnModeDraw.addEventListener('click', () => {
        state.mode = 'draw';
        btnModeDraw.classList.add('active');
        btnModeSelect.classList.remove('active');
        canvasOriginal.style.cursor = 'crosshair';
    });

    // ===== Slider displays =====
    bgThreshold.addEventListener('input', () => {
        bgThresholdVal.textContent = bgThreshold.value;
    });

    textRadius.addEventListener('input', () => {
        textRadiusVal.textContent = textRadius.value;
    });

    // ===== Detect Elements =====
    btnDetect.addEventListener('click', async () => {
        if (state.activeIndex < 0) return;

        const img = state.images[state.activeIndex];
        showProgress('Detecting UI elements...', 30);

        try {
            const data = await apiFetch(
                `/detect-elements?session_id=${img.session_id}` +
                `&min_size=${cropMinSize.value}` +
                `&padding=${cropPadding.value}`
            );

            state.elements = data.elements;
            drawOriginal();

            showProgress(`Found ${data.elements.length} elements`, 100);
            setTimeout(hideProgress, 1500);
        } catch (err) {
            alert('Detection failed: ' + err.message);
            hideProgress();
        }
    });

    // ===== Detect Text =====
    btnDetectText.addEventListener('click', async () => {
        if (state.activeIndex < 0) return;

        const img = state.images[state.activeIndex];
        showProgress('Detecting text (OCR)... This may take a moment.', 20);

        try {
            const data = await apiFetch(`/detect-text?session_id=${img.session_id}`);

            state.textRegions = data.text_regions;
            textControls.classList.remove('hidden');
            drawOriginal();

            showProgress(`Found ${data.text_regions.length} text regions`, 100);
            setTimeout(hideProgress, 1500);
        } catch (err) {
            alert('Text detection failed: ' + err.message);
            hideProgress();
        }
    });

    btnSelectAllText.addEventListener('click', () => {
        state.textRegions.forEach((r) => { r.selected = true; });
        drawOriginal();
    });

    btnDeselectAllText.addEventListener('click', () => {
        state.textRegions.forEach((r) => { r.selected = false; });
        drawOriginal();
    });

    // ===== Process =====
    btnProcess.addEventListener('click', async () => {
        if (state.activeIndex < 0) return;

        const img = state.images[state.activeIndex];
        const settings = {
            remove_bg: chkBgRemove.checked,
            bg_method: bgMethod.value,
            bg_threshold: parseInt(bgThreshold.value),
            remove_text: chkTextRemove.checked,
            text_method: textMethod.value,
            text_radius: parseInt(textRadius.value),
        };

        showProgress('Processing image...', 10);

        try {
            // If no elements detected and auto-detect is on, detect first
            if (state.elements.length === 0 && chkAutoDetect.checked) {
                showProgress('Auto-detecting elements...', 20);
                const detectData = await apiFetch(
                    `/detect-elements?session_id=${img.session_id}` +
                    `&min_size=${cropMinSize.value}` +
                    `&padding=${cropPadding.value}`
                );
                state.elements = detectData.elements;
                drawOriginal();
            }

            showProgress('Running pipeline...', 40);

            const data = await apiFetch('/process', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: img.session_id,
                    settings,
                    elements: state.elements,
                    text_regions: state.textRegions,
                }),
            });

            showProgress('Rendering results...', 80);

            // Show processed preview
            if (data.processed_preview) {
                drawProcessed(data.processed_preview);
            }

            // Show gallery
            renderGallery(data.crops);
            btnDownloadAll.disabled = false;
            btnExportPptx.disabled = false;

            showProgress('Done!', 100);
            setTimeout(hideProgress, 1500);
        } catch (err) {
            alert('Processing failed: ' + err.message);
            hideProgress();
        }
    });

    // ===== Gallery =====
    function renderGallery(crops) {
        gallerySection.classList.remove('hidden');
        gallery.innerHTML = '';

        crops.forEach((crop) => {
            const card = document.createElement('div');
            card.className = 'gallery-card';
            card.innerHTML = `
                <div class="thumb">
                    <img src="data:image/png;base64,${crop.preview}" alt="Element ${crop.id}">
                </div>
                <div class="card-footer">
                    <span class="label">#${crop.id}</span>
                    <span class="size-info">${crop.width}x${crop.height}</span>
                    <a href="${crop.download}" download="${crop.filename}">Download</a>
                </div>
            `;
            gallery.appendChild(card);
        });
    }

    // ===== Download All =====
    btnDownloadAll.addEventListener('click', () => {
        if (state.activeIndex < 0) return;
        const img = state.images[state.activeIndex];
        window.location.href = `/download-all?session_id=${img.session_id}`;
    });

    // ===== PPTX Export =====
    const pptxModal = $('#pptx-modal');
    const pptxModalClose = $('#pptx-modal-close');
    const pptxModalCancel = $('#pptx-modal-cancel');
    const pptxModalExport = $('#pptx-modal-export');
    const pptxLayout = $('#pptx-layout');
    const pptxGridColsField = $('#pptx-grid-cols-field');
    const pptxBgColor = $('#pptx-bg-color');
    const pptxBgColorHex = $('#pptx-bg-color-hex');

    btnExportPptx.addEventListener('click', () => {
        pptxModal.classList.remove('hidden');
    });

    pptxModalClose.addEventListener('click', () => {
        pptxModal.classList.add('hidden');
    });

    pptxModalCancel.addEventListener('click', () => {
        pptxModal.classList.add('hidden');
    });

    pptxModal.addEventListener('click', (e) => {
        if (e.target === pptxModal) {
            pptxModal.classList.add('hidden');
        }
    });

    pptxLayout.addEventListener('change', () => {
        pptxGridColsField.style.display =
            pptxLayout.value === 'grid' ? '' : 'none';
    });

    pptxBgColor.addEventListener('input', () => {
        pptxBgColorHex.textContent = pptxBgColor.value.toUpperCase();
    });

    pptxModalExport.addEventListener('click', async () => {
        if (state.activeIndex < 0) return;

        const img = state.images[state.activeIndex];
        const payload = {
            session_id: img.session_id,
            layout: pptxLayout.value,
            slide_size: $('#pptx-slide-size').value,
            title: $('#pptx-title').value,
            include_title_slide: $('#pptx-title-slide').checked,
            grid_cols: parseInt($('#pptx-grid-cols').value) || 0,
            bg_color: pptxBgColor.value,
            margin: parseFloat($('#pptx-margin').value) || 0.5,
            elements: state.elements,
        };

        pptxModal.classList.add('hidden');
        showProgress('Generating PPTX...', 30);

        try {
            const resp = await fetch('/export-pptx', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });

            if (!resp.ok) {
                const err = await resp.json().catch(() => ({ error: 'Export failed' }));
                throw new Error(err.error || 'Export failed');
            }

            showProgress('Downloading PPTX...', 80);

            const blob = await resp.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = resp.headers.get('Content-Disposition')
                ?.match(/filename="?([^"]+)"?/)?.[1]
                || 'elements.pptx';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);

            showProgress('PPTX exported!', 100);
            setTimeout(hideProgress, 1500);
        } catch (err) {
            alert('PPTX export failed: ' + err.message);
            hideProgress();
        }
    });

    // ===== Reset =====
    btnReset.addEventListener('click', () => {
        state.images = [];
        state.activeIndex = -1;
        state.elements = [];
        state.textRegions = [];
        state.processedPreview = null;
        state.zoom = 1;
        state.panX = 0;
        state.panY = 0;
        originalImage = null;

        imageListSection.classList.add('hidden');
        workspace.classList.add('hidden');
        gallerySection.classList.add('hidden');
        imageList.innerHTML = '';
        gallery.innerHTML = '';
        noPreview.classList.remove('hidden');
        btnDownloadAll.disabled = true;
        btnExportPptx.disabled = true;
        textControls.classList.add('hidden');
        fileInput.value = '';

        ctxOriginal.clearRect(0, 0, canvasOriginal.width, canvasOriginal.height);
        ctxProcessed.clearRect(0, 0, canvasProcessed.width, canvasProcessed.height);
    });

    // ===== Window resize =====
    window.addEventListener('resize', () => {
        if (originalImage) {
            drawOriginal();
        }
    });

})();
