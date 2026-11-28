"""Safe image validation and storage for SmartWelcome uploads."""

from __future__ import annotations

import io
import os
import uuid
import warnings
from typing import Iterable

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTOS = 5
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_TOTAL_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 12_000
MAX_OUTPUT_DIMENSION = 2_560
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
FORMAT_EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}

# Pillow raises a warning for decompression bombs. Treat it as a hard failure.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class ImageUploadError(ValueError):
    """Raised when an uploaded image is invalid or exceeds configured limits."""


def _read_upload(upload, max_photo_bytes: int = MAX_PHOTO_BYTES) -> bytes:
    filename = getattr(upload, "filename", "") or ""
    if not filename or "." not in filename:
        raise ImageUploadError("Each uploaded file must be a JPG, PNG or WEBP image.")

    extension = filename.rsplit(".", 1)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ImageUploadError("Only JPG, JPEG, PNG and WEBP images are allowed.")

    stream = getattr(upload, "stream", None)
    if stream is None:
        raise ImageUploadError("The uploaded image could not be read.")

    try:
        stream.seek(0)
        raw = stream.read(max_photo_bytes + 1)
        stream.seek(0)
    except Exception as exc:
        raise ImageUploadError("The uploaded image could not be read.") from exc

    if not raw:
        raise ImageUploadError("An uploaded image is empty.")
    if len(raw) > max_photo_bytes:
        raise ImageUploadError(f"Each photo must be {max_photo_bytes // (1024 * 1024)} MB or smaller.")
    return raw


def _prepare_image(raw: bytes) -> tuple[bytes, str]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as probe:
                image_format = (probe.format or "").upper()
                if image_format not in FORMAT_EXTENSIONS:
                    raise ImageUploadError("Only genuine JPG, PNG and WEBP images are allowed.")
                probe.verify()

            with Image.open(io.BytesIO(raw)) as source:
                width, height = source.size
                if (
                    width <= 0
                    or height <= 0
                    or width > MAX_IMAGE_DIMENSION
                    or height > MAX_IMAGE_DIMENSION
                    or width * height > MAX_IMAGE_PIXELS
                ):
                    raise ImageUploadError("The image dimensions are too large.")

                image = ImageOps.exif_transpose(source)
                image.thumbnail(
                    (MAX_OUTPUT_DIMENSION, MAX_OUTPUT_DIMENSION),
                    Image.Resampling.LANCZOS,
                )

                output = io.BytesIO()
                if image_format == "JPEG":
                    if image.mode not in ("RGB", "L"):
                        image = image.convert("RGB")
                    image.save(output, format="JPEG", quality=88, optimize=True)
                elif image_format == "PNG":
                    if image.mode not in ("RGB", "RGBA", "L", "LA"):
                        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    image.save(output, format="PNG", optimize=True)
                else:  # WEBP
                    if image.mode not in ("RGB", "RGBA"):
                        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    image.save(output, format="WEBP", quality=88, method=5)

                return output.getvalue(), FORMAT_EXTENSIONS[image_format]

    except ImageUploadError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ImageUploadError("The selected file is not a valid supported image.") from exc


def save_uploaded_photos(
    files: Iterable,
    upload_folder: str,
    max_photos: int = MAX_PHOTOS,
    max_photo_bytes: int = MAX_PHOTO_BYTES,
) -> list[str]:
    """Validate every file, normalize metadata/orientation, then save atomically.

    Files are assigned random server-generated names. Original filenames are never
    used as storage paths. Existing call sites can pass Flask FileStorage objects.
    """
    selected = [item for item in files if item is not None and getattr(item, "filename", "")]
    if len(selected) > max_photos:
        raise ImageUploadError(f"You can upload a maximum of {max_photos} photos.")

    prepared: list[tuple[str, bytes]] = []
    total_bytes = 0

    for upload in selected:
        raw = _read_upload(upload, max_photo_bytes=max_photo_bytes)
        if len(raw) > max_photo_bytes:
            raise ImageUploadError(f"Each photo must be {max_photo_bytes // (1024 * 1024)} MB or smaller.")
        total_bytes += len(raw)
        if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
            raise ImageUploadError("The combined photo upload must be 25 MB or smaller.")

        normalized_bytes, extension = _prepare_image(raw)
        prepared.append((f"{uuid.uuid4().hex}.{extension}", normalized_bytes))

    os.makedirs(upload_folder, exist_ok=True)
    saved: list[str] = []
    try:
        for filename, content in prepared:
            destination = os.path.join(upload_folder, filename)
            with open(destination, "xb") as output:
                output.write(content)
            saved.append(filename)
    except Exception:
        delete_uploaded_photos(saved, upload_folder)
        raise

    return saved


def delete_uploaded_photos(filenames: Iterable[str], upload_folder: str) -> None:
    """Delete only simple filenames inside the configured upload directory."""
    for filename in filenames:
        if not isinstance(filename, str) or not filename or os.path.basename(filename) != filename:
            continue
        path = os.path.join(upload_folder, filename)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            # A cleanup failure should not turn a successful API response into a crash.
            pass
