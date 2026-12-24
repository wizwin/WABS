import traceback
from pathlib import Path
from fastapi.responses import FileResponse, Response
import backend.app.shared_state as shared_state



def get_cv2_dnn_backends():
    try:
        import cv2
    except ImportError:
        return 0, 0
    has_cuda = False
    try:
        if cv2 is not None and hasattr(cv2, 'cuda') and cv2.cuda.getCudaEnabledDeviceCount() > 0:
            has_cuda = True
    except Exception:
        pass
    if has_cuda:
        return getattr(cv2.dnn, 'DNN_BACKEND_CUDA', 0), getattr(cv2.dnn, 'DNN_TARGET_CUDA', 0)
    return getattr(cv2.dnn, 'DNN_BACKEND_DEFAULT', 0), getattr(cv2.dnn, 'DNN_TARGET_CPU', 0)

def generate_photo_thumbnail(file_path: Path, cached_thumb: Path) -> bool:
    success = False
    is_gif = file_path.suffix.lower() == ".gif"
    if not is_gif:
        try:
            import cv2
        except ImportError:
            cv2 = None
        if cv2 is not None:
            try:
                import numpy as np
                with open(file_path, 'rb') as f:
                    img_array = np.frombuffer(f.read(), np.uint8)
                img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                if img is not None:
                    height, width = img.shape[:2]
                    scaling_factor = min(400 / width, 400 / height)
                    if scaling_factor < 1.0:
                        new_size = (int(width * scaling_factor), int(height * scaling_factor))
                        resized_img = cv2.resize(img, new_size, interpolation=cv2.INTER_AREA)
                    else:
                        resized_img = img
                        
                    is_success, buffer = cv2.imencode(".jpg", resized_img)
                    if is_success:
                        with open(str(cached_thumb), "wb") as f:
                            f.write(buffer.tobytes())
                        success = True
            except Exception as e:
                print(f"OpenCV photo cache failed for {file_path.name}: {e}")
            
    if not success:
        try:
            from PIL import Image, ImageOps
            with Image.open(file_path) as pil_img:
                try:
                    pil_img.seek(0)
                except Exception:
                    pass
                if pil_img.mode in ('RGBA', 'LA') or (pil_img.mode == 'P' and 'transparency' in pil_img.info):
                    bg = Image.new("RGB", pil_img.size, (255, 255, 255))
                    if pil_img.mode == 'P':
                        pil_img = pil_img.convert('RGBA')
                    mask = pil_img.split()[3] if pil_img.mode == 'RGBA' else pil_img.split()[1]
                    bg.paste(pil_img, mask=mask)
                    pil_img = bg
                elif pil_img.mode != 'RGB':
                    pil_img = pil_img.convert('RGB')
                pil_img = ImageOps.exif_transpose(pil_img)
                pil_img.thumbnail((400, 400), Image.Resampling.LANCZOS)
                pil_img.save(str(cached_thumb), "JPEG", quality=85)
                success = True
        except Exception as e:
            print(f"Pillow photo cache fallback failed for {file_path.name}: {e}")

    return success


def generate_video_thumbnail(file_path: Path, cached_thumb: Path) -> bool:
    try:
        import cv2
    except ImportError:
        cv2 = None
    if cv2 is not None:
        try:
            hw_params = []
            if hasattr(cv2, 'CAP_PROP_HW_ACCELERATION') and hasattr(cv2, 'VIDEO_ACCELERATION_ANY'):
                hw_params = [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY]

            # Try FFmpeg backend first for speed, fallback to auto-discovery for H.265/HEVC
            if hw_params:
                cap = cv2.VideoCapture(str(file_path), cv2.CAP_FFMPEG, hw_params)
                if not cap.isOpened():
                    cap = cv2.VideoCapture(str(file_path), cv2.CAP_ANY, hw_params)
            else:
                cap = cv2.VideoCapture(str(file_path), cv2.CAP_FFMPEG)

            if not cap.isOpened():
                cap = cv2.VideoCapture(str(file_path))
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if frame_count > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_count * 0.1)) # Skip to 10% to avoid black start frames
            success, frame = cap.read()
            if not success:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                success, frame = cap.read()

            # Software fallback: if hardware acceleration opened the video but failed to read frames
            if not success and hw_params:
                cap.release()
                cap = cv2.VideoCapture(str(file_path)) # Open with CAP_ANY without hardware acceleration
                if cap.isOpened():
                    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    if frame_count > 0:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_count * 0.1))
                    success, frame = cap.read()
                    if not success:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        success, frame = cap.read()

            if success:
                height, width = frame.shape[:2]
                scaling_factor = min(400 / width, 300 / height)
                new_size = (int(width * scaling_factor), int(height * scaling_factor))
                resized_frame = cv2.resize(frame, new_size, interpolation=cv2.INTER_AREA)
                is_success, buffer = cv2.imencode(".jpg", resized_frame)
                if is_success:
                    with open(str(cached_thumb), "wb") as f:
                        f.write(buffer.tobytes())
                cap.release()
                return is_success
            cap.release()
        except Exception as e:
            print(f"ERROR: Video thumbnail error for {file_path}: {e}")
            traceback.print_exc()
    return False


def generate_document_thumbnail(file_path: Path, cached_thumb: Path, theme: str) -> Response | None:
    if file_path.suffix.lower() == ".pdf":
        with shared_state.MEMORY_LOCK:
            try:
                import fitz
            except Exception as e:
                print(f"Warning: Failed to import fitz for PDF thumbnail: {e}")
                fitz = None
        if fitz is not None:
            try:
                doc = fitz.open(str(file_path))
                
                if doc.needs_pass:
                    doc.close()
                    bg_fill = '#f8fafc' if theme == 'light' else '#111827'
                    text_fill_1 = '#0f172a' if theme == 'light' else '#94a3b8'
                    text_fill_2 = '#334155' if theme == 'light' else '#64748b'
                    placeholder = f"""
<svg xmlns='http://www.w3.org/2000/svg' width='400' height='300' viewBox='0 0 400 300'>
  <rect width='400' height='300' fill='{bg_fill}'/>
  <text x='50%' y='45%' fill='{text_fill_1}' font-family='Segoe UI,Arial' font-size='22' text-anchor='middle'>Preview unavailable</text>
  <text x='50%' y='60%' fill='{text_fill_2}' font-family='Segoe UI,Arial' font-size='16' text-anchor='middle'>ENCRYPTED PDF</text>
</svg>
""".strip()
                    return Response(content=placeholder, media_type='image/svg+xml', headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"})

                page = doc.load_page(0)
                pix = page.get_pixmap(matrix=fitz.Matrix(0.5, 0.5))
                pix.save(str(cached_thumb))
                doc.close()
                if cached_thumb.exists():
                    return FileResponse(str(cached_thumb), media_type="image/jpeg")
            except Exception as e:
                print(f"ERROR: PDF thumbnail error for {file_path}: {e}")
                traceback.print_exc()
    elif file_path.suffix.lower() == ".docx":
        with shared_state.MEMORY_LOCK:
            try:
                import docx
            except Exception as e:
                print(f"Warning: Failed to import docx for thumbnail: {e}")
                docx = None
        if docx is not None:
            try:
                doc = docx.Document(str(file_path))
                lines = []
                for p in doc.paragraphs:
                    if p.text.strip():
                        lines.append(p.text.strip())
                    if len(lines) >= 11:
                        break
                
                text_fill = '#0f172a' if theme == 'light' else '#cbd5e1'
                svg_lines = ""
                y = 28
                for line in lines:
                    clean_line = "".join(c for c in line[:50] if c.isprintable() or c == '\t').replace('\t', '    ')
                    safe_line = clean_line.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                    svg_lines += f"<text x='16' y='{y}' fill='{text_fill}' font-family='monospace' font-size='13'>{safe_line}</text>\n"
                    y += 24
                    
                bg_fill = '#f8fafc' if theme == 'light' else '#0f172a'
                text_svg = f"<svg xmlns='http://www.w3.org/2000/svg' width='400' height='300' viewBox='0 0 400 300'>\n  <rect width='400' height='300' fill='{bg_fill}'/>\n{svg_lines}</svg>"
                return Response(content=text_svg, media_type='image/svg+xml')
            except Exception as e:
                print(f"ERROR: DOCX thumbnail error for {file_path}: {e}")
    else:
        text_extensions = [".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml", ".py", ".js", ".html", ".htm", ".css", ".c", ".cpp", ".h", ".java", ".cs", ".go", ".rs", ".rb", ".php", ".sh", ".bat", ".sql"]
        if file_path.suffix.lower() in text_extensions:
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = [f.readline().rstrip('\n') for _ in range(11)]
                
                text_fill = '#0f172a' if theme == 'light' else '#cbd5e1'
                svg_lines = ""
                y = 28
                for line in lines:
                    clean_line = "".join(c for c in line[:50] if c.isprintable() or c == '\t').replace('\t', '    ')
                    safe_line = clean_line.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                    svg_lines += f"<text x='16' y='{y}' fill='{text_fill}' font-family='monospace' font-size='13'>{safe_line}</text>\n"
                    y += 24
                    
                bg_fill = '#f8fafc' if theme == 'light' else '#0f172a'
                text_svg = f"<svg xmlns='http://www.w3.org/2000/svg' width='400' height='300' viewBox='0 0 400 300'>\n  <rect width='400' height='300' fill='{bg_fill}'/>\n{svg_lines}</svg>"
                return Response(content=text_svg, media_type='image/svg+xml')
            except Exception as e:
                print(f"ERROR: Text thumbnail error for {file_path}: {e}")
                traceback.print_exc()
    return None

def _evaluate_image_faces(file_path, yunet_path: str):
    import backend.app.state as app_state
    is_scan_active = app_state.face_scanner_running or app_state.combined_scanner_running
    if (is_scan_active and (app_state.STATE.get("stopped") or app_state.STATE.get("face_scanner_stopped") or app_state.STATE.get("combined_scanner_stopped"))) or app_state.STATE.get("cancel_data_operation"):
        return []
        
    import numpy as np
    try:
        import cv2
    except ImportError:
        cv2 = None

    if cv2 is None:
        return []

    try:
        # Read dimensions first using PIL to optimize image decoding
        from PIL import Image
        decode_scale = 1.0
        width, height = 0, 0
        try:
            with Image.open(str(file_path)) as pil_img:
                width, height = pil_img.size
        except Exception:
            pass

        # Filter out very small images/icons from face scans (e.g., width < 100 or height < 100)
        if width > 0 and height > 0 and (width < 100 or height < 100):
            return []

        with open(file_path, 'rb') as f:
            img_array = np.frombuffer(f.read(), np.uint8)
        img = None
        
        # If JPEG and very large, use scale-on-decode flags
        if width > 0 and height > 0 and str(file_path).lower().endswith(('.jpg', '.jpeg')):
            max_dim = max(width, height)
            if max_dim >= 3200:
                img = cv2.imdecode(img_array, cv2.IMREAD_REDUCED_COLOR_4)
                decode_scale = 0.25
            elif max_dim >= 1600:
                img = cv2.imdecode(img_array, cv2.IMREAD_REDUCED_COLOR_2)
                decode_scale = 0.5

        if img is None:
            img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

        if img is None:
            return []

        # Check original dimensions again if PIL failed to read them
        if img is not None and (width == 0 or height == 0):
            h_dec, w_dec = img.shape[:2]
            orig_w = int(w_dec / decode_scale)
            orig_h = int(h_dec / decode_scale)
            if orig_w < 100 or orig_h < 100:
                return []
        
        dec_h, dec_w = img.shape[:2]
        target_dim = 800
        scale = 1.0
        if max(dec_h, dec_w) > target_dim:
            scale = target_dim / max(dec_h, dec_w)
            new_w, new_h = int(dec_w * scale), int(dec_h * scale)
            det_img = cv2.resize(img, (new_w, new_h))
        else:
            det_img = img

        backend_id, target_id = get_cv2_dnn_backends()
        
        try:
            detector = cv2.FaceDetectorYN.create(yunet_path, "", (det_img.shape[1], det_img.shape[0]), 0.9, 0.3, 5000, backend_id, target_id)
        except Exception:
            detector = cv2.FaceDetectorYN.create(yunet_path, "", (det_img.shape[1], det_img.shape[0]))
        success, faces = detector.detect(det_img)
        
        results = []
        if faces is not None:
            for face in faces:
                # Coordinate in det_img space
                det_x, det_y, det_w, det_h = face[:4]
                
                # Scale back to img (decoded) space for cropping
                x_img = max(0, int(det_x / scale))
                y_img = max(0, int(det_y / scale))
                w_img = int(det_w / scale)
                h_img = int(det_h / scale)
                
                # Scale back to original dimensions for area calculation
                w_orig = int(det_w / (scale * decode_scale))
                h_orig = int(det_h / (scale * decode_scale))
                face_area = w_orig * h_orig
                
                face_crop = img[y_img:y_img+h_img, x_img:x_img+w_img]
                sharpness = 0.0
                if face_crop.size > 0:
                    gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY)
                    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
                results.append({
                    "area": face_area,
                    "sharpness": sharpness,
                    "score": float(np.sqrt(face_area)) * sharpness if face_area > 0 else 0.0
                })
        return results
    except Exception:
        return []


def extract_audio_cover_art(file_path: Path) -> bytes | None:
    try:
        import mutagen
        audio = mutagen.File(str(file_path))
        if audio is None:
            return None
        
        # 1. MP3 / ID3 tags (APIC frames)
        if hasattr(audio, 'tags') and audio.tags:
            for key in audio.tags.keys():
                if key.startswith("APIC"):
                    apic = audio.tags[key]
                    if hasattr(apic, 'data') and apic.data:
                        return apic.data
            
            # WMA (ASF) uses "WM/Picture"
            if "WM/Picture" in audio.tags:
                wmpicture = audio.tags["WM/Picture"]
                if isinstance(wmpicture, list) and len(wmpicture) > 0:
                    pic = wmpicture[0]
                    if hasattr(pic, 'data') and pic.data:
                        return pic.data
                    elif isinstance(pic, bytes):
                        return pic
                elif hasattr(wmpicture, 'data') and wmpicture.data:
                    return wmpicture.data
                elif isinstance(wmpicture, bytes):
                    return wmpicture
        
        # 2. MP4 / M4A (covr)
        if 'covr' in audio:
            covr = audio['covr']
            if isinstance(covr, list) and len(covr) > 0:
                pic = covr[0]
                if isinstance(pic, bytes):
                    return pic
                elif hasattr(pic, 'data'):
                    return pic.data
                else:
                    return bytes(pic)
            elif isinstance(covr, bytes):
                return covr
        
        # 3. FLAC / OGG (audio.pictures)
        if hasattr(audio, 'pictures') and audio.pictures:
            for pic in audio.pictures:
                if hasattr(pic, 'data') and pic.data:
                    return pic.data
                
        # 4. Vorbis Comments with metadata_block_picture
        if hasattr(audio, 'tags') and audio.tags:
            if 'metadata_block_picture' in audio.tags:
                import base64
                from mutagen.flac import Picture
                pic_data_b64 = audio.tags['metadata_block_picture']
                if isinstance(pic_data_b64, list) and len(pic_data_b64) > 0:
                    pic_data_b64 = pic_data_b64[0]
                try:
                    pic_data = base64.b64decode(pic_data_b64)
                    picture = Picture(pic_data)
                    return picture.data
                except Exception:
                    pass
                    
    except Exception as e:
        print(f"Error extracting cover art from {file_path}: {e}")
    return None


def generate_audio_thumbnail(file_path: Path, cached_thumb: Path) -> bool:
    import io
    try:
        img_bytes = extract_audio_cover_art(file_path)
        if not img_bytes:
            return False
            
        success = False
        try:
            import cv2
            import numpy as np
            nparr = np.frombuffer(img_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img is not None:
                height, width = img.shape[:2]
                scaling_factor = min(400 / width, 400 / height)
                if scaling_factor < 1.0:
                    new_size = (int(width * scaling_factor), int(height * scaling_factor))
                    resized_img = cv2.resize(img, new_size, interpolation=cv2.INTER_AREA)
                else:
                    resized_img = img
                    
                is_success, buffer = cv2.imencode(".jpg", resized_img)
                if is_success:
                    with open(str(cached_thumb), "wb") as f:
                        f.write(buffer.tobytes())
                    success = True
        except Exception as e:
            print(f"OpenCV audio cache failed for {file_path.name}: {e}")
            
        if not success:
            try:
                from PIL import Image
                pil_img = Image.open(io.BytesIO(img_bytes))
                if pil_img.mode != 'RGB':
                    pil_img = pil_img.convert('RGB')
                pil_img.thumbnail((400, 400), Image.Resampling.LANCZOS)
                pil_img.save(str(cached_thumb), "JPEG", quality=85)
                success = True
            except Exception as e:
                print(f"Pillow audio cache fallback failed for {file_path.name}: {e}")
                
        return success
    except Exception as e:
        print(f"ERROR: Audio thumbnail generation failed for {file_path.name}: {e}")
    return False