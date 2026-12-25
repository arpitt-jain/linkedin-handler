"""Local PDF text extraction and image OCR for certificate processing."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader

from handler_app.config import DesktopSettings
from handler_app.pilot_reuse import DomainValidationError, get_logger

logger = get_logger("desktop.ocr")

_WINDOWS_TESSERACT_PATHS = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)
_MACOS_TESSERACT_PATHS = (
    Path("/opt/homebrew/bin/tesseract"),
    Path("/usr/local/bin/tesseract"),
)


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    text: str
    method: str
    warnings: list[str]


def find_tesseract_binary(settings: DesktopSettings) -> str | None:
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).is_file():
        return settings.tesseract_cmd
    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd and Path(env_cmd).is_file():
        return env_cmd
    in_path = shutil.which("tesseract")
    if in_path:
        return in_path
    for candidate in _WINDOWS_TESSERACT_PATHS + _MACOS_TESSERACT_PATHS:
        if candidate.is_file():
            return str(candidate)
    return None


def _resolve_macos_vision_binary() -> Path | None:
    if sys.platform != "darwin":
        return None
    override = os.environ.get("LINKEDIN_HANDLER_MACOS_OCR_BIN", "").strip()
    if override:
        p = Path(override)
        return p if p.is_file() else None
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend(
            [
                exe_dir / "linkedin-handler-ocr",
                exe_dir.parent / "bin" / "linkedin-handler-ocr",
                exe_dir.parent / "llama" / "linkedin-handler-ocr",
            ]
        )
    here = Path(__file__).resolve()
    candidates.extend(
        [
            here.parents[2] / "macos_bin" / "linkedin-handler-ocr",
            here.parents[2] / "dist" / "linkedin-handler-backend" / "linkedin-handler-ocr",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            if not os.access(candidate, os.X_OK):
                try:
                    os.chmod(candidate, 0o755)
                except OSError:
                    pass
            return candidate
    return None


def _ocr_with_tesseract(image: Image.Image, tesseract_path: str) -> str:
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = tesseract_path
    gray = ImageOps.grayscale(image)
    if gray.width < 1200:
        scale = max(2, min(3, 1600 // max(1, gray.width)))
        gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)
    return pytesseract.image_to_string(gray, config="--psm 6").strip()


def _ocr_with_windows_winrt(image: Image.Image) -> str:
    """Best-effort Windows 10/11 built-in WinRT OCR fallback when Tesseract is absent."""
    if os.name != "nt":
        return ""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        image.convert("RGB").save(tmp_path, format="PNG")
        ps_script = f"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
function Await($WinRtTask, $ResultType) {{
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethodDefinition }} | Select-Object -First 1).MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $netTask.Wait() | Out-Null
  return $netTask.Result
}}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{str(tmp_path).replace("'", "''")}')) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {{ exit 0 }}
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
Write-Output $result.Text
"""
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
        return ""
    except Exception:
        return ""
    finally:
        tmp_path.unlink(missing_ok=True)


def _ocr_with_macos_vision(image: Image.Image) -> str:
    """Use native macOS Vision framework via compiled helper or /usr/bin/swift."""
    if sys.platform != "darwin":
        return ""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        image.convert("RGB").save(tmp_path, format="PNG")
        helper = _resolve_macos_vision_binary()
        if helper is not None:
            proc = subprocess.run(
                [str(helper), str(tmp_path)],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()

        swift_script = Path(__file__).resolve().parents[3] / "scripts" / "macos_vision_ocr.swift"
        swift_bin = shutil.which("swift") or ("/usr/bin/swift" if Path("/usr/bin/swift").is_file() else None)
        if swift_bin and swift_script.is_file():
            proc = subprocess.run(
                [swift_bin, str(swift_script), str(tmp_path)],
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        return ""
    except Exception:
        return ""
    finally:
        tmp_path.unlink(missing_ok=True)


def _ocr_image(image: Image.Image, settings: DesktopSettings) -> tuple[str, str, list[str]]:
    warnings: list[str] = []
    if sys.platform == "darwin":
        mac_text = _ocr_with_macos_vision(image)
        if mac_text:
            return mac_text, "macos_vision_ocr", warnings

    tesseract_path = find_tesseract_binary(settings)
    if tesseract_path:
        try:
            text = _ocr_with_tesseract(image, tesseract_path)
            if text:
                return text, "tesseract_ocr", warnings
            warnings.append("Tesseract OCR returned empty text for the image.")
        except Exception as exc:
            logger.warning("Tesseract OCR failed (%s); trying OS OCR fallback.", type(exc).__name__)
            warnings.append(f"Tesseract OCR error ({type(exc).__name__}).")
    elif sys.platform != "darwin":
        warnings.append("Tesseract binary not found; attempted Windows built-in OCR.")

    win_text = _ocr_with_windows_winrt(image)
    if win_text:
        return win_text, "windows_winrt_ocr", warnings

    if not tesseract_path:
        if sys.platform == "darwin":
            warnings.append(
                "macOS Vision/Tesseract OCR could not read text from the image; enter fields manually or upload a PDF."
            )
        else:
            warnings.append(
                "Install Tesseract OCR (C:\\Program Files\\Tesseract-OCR\\tesseract.exe) or enter fields manually."
            )
    return "", "ocr_unavailable", warnings


def extract_certificate_text(
    *,
    raw_bytes: bytes,
    mime_type: str,
    settings: DesktopSettings,
) -> ExtractionResult:
    """Extract readable text from PDF, JPG, or PNG certificates without inventing data."""
    if mime_type == "application/pdf":
        warnings: list[str] = []
        pdf_chunks: list[str] = []
        try:
            reader = PdfReader(BytesIO(raw_bytes))
            for page in reader.pages[:6]:
                extracted = (page.extract_text() or "").strip()
                if extracted:
                    pdf_chunks.append(extracted)
        except Exception as exc:
            raise DomainValidationError(
                f"Could not read PDF certificate ({type(exc).__name__})."
            ) from exc

        combined_pdf = "\n\n".join(pdf_chunks).strip()
        if len(combined_pdf) >= 40:
            return ExtractionResult(text=combined_pdf[:15000], method="pypdf_text", warnings=warnings)

        # Fallback for scanned/image-based PDF certificates: render first 2 pages via pypdfium2
        try:
            import pypdfium2 as pdfium

            pdf_doc = pdfium.PdfDocument(raw_bytes)
            ocr_pages: list[str] = []
            used_method = "pdf_ocr"
            for idx in range(min(2, len(pdf_doc))):
                page = pdf_doc[idx]
                bitmap = page.render(scale=2.0)
                pil_img = bitmap.to_pil()
                text, method, page_warnings = _ocr_image(pil_img, settings)
                warnings.extend(page_warnings)
                if text:
                    ocr_pages.append(text)
                    used_method = f"pypdfium2+{method}"
            combined_ocr = "\n\n".join(ocr_pages).strip()
            if combined_ocr:
                return ExtractionResult(
                    text=combined_ocr[:15000],
                    method=used_method,
                    warnings=warnings,
                )
        except Exception as exc:
            warnings.append(f"PDF raster OCR fallback failed ({type(exc).__name__}).")

        return ExtractionResult(text=combined_pdf[:15000], method="pypdf_sparse", warnings=warnings)

    # Image certificate (PNG/JPG)
    try:
        image = Image.open(BytesIO(raw_bytes))
        image.load()
    except Exception as exc:
        raise DomainValidationError(
            f"Could not decode certificate image ({type(exc).__name__})."
        ) from exc

    text, method, warnings = _ocr_image(image, settings)
    return ExtractionResult(text=text[:15000], method=method, warnings=warnings)
