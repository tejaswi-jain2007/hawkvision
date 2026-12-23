import cv2
import json
import numpy as np
from pathlib import Path
from typing import List, Dict, Any, Tuple
from app.core.config import DEFAULT_BLUR_THRESHOLD, MAX_IMAGE_DIMENSION

MIN_IMAGE_WIDTH = 640
MIN_IMAGE_HEIGHT = 480
MIN_CONTRAST_STD = 18.0
MIN_BRIGHTNESS = 25.0
MAX_BRIGHTNESS = 235.0
MIN_SIFT_FEATURES = 100


def calculate_blur_score(image: np.ndarray) -> float:
    """Computes the variance of the Laplacian as a metric for sharpness/blur."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    laplacian = cv2.Laplacian(gray, cv2.CV_64F)
    return float(laplacian.var())


def compute_dhash(image: np.ndarray, hash_size: int = 8) -> int:
    """Computes a 64-bit difference hash (dHash) for near-duplicate detection."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    return sum([1 << i for i, v in enumerate(diff.flatten()) if v])


def hamming_distance(h1: int, h2: int) -> int:
    return bin(h1 ^ h2).count("1")


def estimate_sky_mask(image: np.ndarray) -> Tuple[np.ndarray, float]:
    """
    Estimates sky region in the upper portion of architectural photos using HSV color
    (low saturation/high value or blue hue) and returns a foreground mask (255 = keep, 0 = sky)
    along with sky fraction.
    """
    h, w = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    # Blue sky or bright overcast sky in upper 45% of image
    upper_limit = int(h * 0.45)
    mask = np.full((h, w), 255, dtype=np.uint8)

    upper_hsv = hsv[:upper_limit, :, :]
    H, S, V = upper_hsv[:, :, 0], upper_hsv[:, :, 1], upper_hsv[:, :, 2]

    blue_sky = (H >= 90) & (H <= 135) & (S >= 25) & (V >= 110)
    bright_sky = (S <= 30) & (V >= 200)
    sky_pixels = blue_sky | bright_sky

    mask[:upper_limit, :][sky_pixels] = 0
    sky_fraction = float(np.sum(sky_pixels)) / float(h * w)
    return mask, sky_fraction


def resize_if_needed(image: np.ndarray, max_dim: int = MAX_IMAGE_DIMENSION) -> Tuple[np.ndarray, bool]:
    """Resizes image if its max dimension exceeds max_dim while preserving aspect ratio."""
    h, w = image.shape[:2]
    if max(h, w) <= max_dim:
        return image, False

    scale = max_dim / float(max(h, w))
    new_w, new_h = int(w * scale), int(h * scale)
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, True


def extract_frames_from_video(
    video_path: Path,
    output_dir: Path,
    fps_sample: float = 1.0,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD
) -> Dict[str, Any]:
    """
    Extracts frames at intervals, validates quality, and writes accepted frames to output_dir.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Unable to open video file: {video_path}")

    video_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_step = max(1, int(round(video_fps / fps_sample)))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    temp_dir = output_dir.parent / "temp_video_frames"
    temp_dir.mkdir(parents=True, exist_ok=True)

    frame_idx = 0
    extracted_raw = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx % frame_step == 0:
            out_path = temp_dir / f"frame_{extracted_raw:05d}.jpg"
            cv2.imwrite(str(out_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            extracted_raw += 1
        frame_idx += 1
    cap.release()

    report = preprocess_image_directory(temp_dir, output_dir, blur_threshold=blur_threshold)
    report["total_video_frames"] = total_frames
    report["extracted_frames"] = report["accepted"]
    report["discarded_blurry"] = report["rejected_reasons"].get("blurry", 0)
    return report


def preprocess_image_directory(
    input_dir: Path,
    output_dir: Path,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD
) -> Dict[str, Any]:
    """
    Phase 2 Image Validation & Quality Report:
    - Format & readability check
    - Resolution check (>= 640x480)
    - Blur detection (Laplacian variance)
    - Duplicate detection (dHash Hamming distance <= 4)
    - Exposure & contrast check
    - SIFT feature availability (excluding sky mask)
    - Pairwise feature overlap check
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Clean previous preprocessed images so stale files don't pollute new runs
    for old_f in output_dir.iterdir():
        if old_f.is_file():
            old_f.unlink()

    valid_extensions = {".jpg", ".jpeg", ".png"}
    files = sorted([f for f in input_dir.iterdir() if f.suffix.lower() in valid_extensions], key=lambda x: x.name)

    sift = cv2.SIFT_create(nfeatures=2000)
    seen_hashes: List[Tuple[str, int]] = []
    accepted_descriptors: List[Tuple[str, np.ndarray]] = []

    processed_count = 0
    discarded_count = 0
    scores = []
    details = []
    rejected_reasons: Dict[str, int] = {}

    def record_rejection(filename: str, reason: str, extra: Dict[str, Any]):
        nonlocal discarded_count
        discarded_count += 1
        rejected_reasons[reason] = rejected_reasons.get(reason, 0) + 1
        entry = {"filename": filename, "status": f"rejected:{reason}"}
        entry.update(extra)
        details.append(entry)

    for file_path in files:
        img = cv2.imread(str(file_path))
        if img is None:
            record_rejection(file_path.name, "corrupt", {"blur_score": 0.0})
            continue

        h, w = img.shape[:2]
        if min(w, h) < min(MIN_IMAGE_WIDTH, MIN_IMAGE_HEIGHT) or max(w, h) < max(MIN_IMAGE_WIDTH, MIN_IMAGE_HEIGHT):
            record_rejection(file_path.name, "low_resolution", {"resolution": f"{w}x{h}"})
            continue

        # Duplicate check
        dhash = compute_dhash(img)
        dup_of = None
        for prev_name, prev_hash in seen_hashes:
            if hamming_distance(dhash, prev_hash) <= 4:
                dup_of = prev_name
                break
        if dup_of is not None:
            record_rejection(file_path.name, "duplicate", {"duplicate_of": dup_of})
            continue
        seen_hashes.append((file_path.name, dhash))

        # Blur check
        blur_score = calculate_blur_score(img)
        scores.append(blur_score)
        if blur_score < blur_threshold:
            record_rejection(file_path.name, "blurry", {"blur_score": round(blur_score, 2)})
            continue

        # Exposure & contrast check
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mean_brightness = float(np.mean(gray))
        contrast_std = float(np.std(gray))
        if mean_brightness < MIN_BRIGHTNESS or mean_brightness > MAX_BRIGHTNESS:
            record_rejection(file_path.name, "poor_exposure", {"brightness": round(mean_brightness, 1)})
            continue
        if contrast_std < MIN_CONTRAST_STD:
            record_rejection(file_path.name, "low_contrast", {"contrast_std": round(contrast_std, 1)})
            continue

        # Resize if needed before feature extraction
        normalized_img, resized = resize_if_needed(img)
        norm_gray = cv2.cvtColor(normalized_img, cv2.COLOR_BGR2GRAY)
        fg_mask, sky_fraction = estimate_sky_mask(normalized_img)

        kp, des = sift.detectAndCompute(norm_gray, fg_mask)
        feature_count = len(kp) if kp is not None else 0
        if feature_count < MIN_SIFT_FEATURES or des is None:
            record_rejection(file_path.name, "insufficient_features", {"features": feature_count, "sky_fraction": round(sky_fraction, 2)})
            continue

        accepted_descriptors.append((file_path.name, des))

        out_path = output_dir / file_path.name
        cv2.imwrite(str(out_path), normalized_img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        processed_count += 1
        details.append({
            "filename": file_path.name,
            "status": "accepted",
            "resolution": f"{normalized_img.shape[1]}x{normalized_img.shape[0]}",
            "blur_score": round(blur_score, 2),
            "brightness": round(mean_brightness, 1),
            "contrast_std": round(contrast_std, 1),
            "sift_features": feature_count,
            "sky_fraction": round(sky_fraction, 2),
            "resized": resized
        })

    # Quick pairwise overlap check among accepted images
    bf = cv2.BFMatcher(cv2.NORM_L2)
    overlap_pairs = 0
    for i in range(len(accepted_descriptors)):
        for j in range(i + 1, len(accepted_descriptors)):
            matches = bf.knnMatch(accepted_descriptors[i][1], accepted_descriptors[j][1], k=2)
            good = sum(1 for m_pair in matches if len(m_pair) == 2 and m_pair[0].distance < 0.75 * m_pair[1].distance)
            if good >= 20:
                overlap_pairs += 1

    avg_score = float(np.mean(scores)) if scores else 0.0
    report = {
        "total_inputs": len(files),
        "accepted": processed_count,
        "discarded": discarded_count,
        "rejected_reasons": rejected_reasons,
        "average_blur_score": round(avg_score, 2),
        "overlapping_image_pairs": overlap_pairs,
        "overlap_sufficient": overlap_pairs >= max(1, processed_count - 1) if processed_count >= 2 else False,
        "details": details
    }

    report_path = output_dir.parent / "image_quality_report.json"
    with open(report_path, "w") as rf:
        json.dump(report, rf, indent=2)

    return report
