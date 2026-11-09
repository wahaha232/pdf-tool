"""PDF 工具：壓縮、解除限制、修復、OCR、合併、拆分與頁面整理。"""

__version__ = "1.2.2"

from .compress import build_gs_args, compress_pdf
from .config import LEVEL_LABELS, LEVELS, load_config, normalize_level
from .format import format_size, format_size_change
from .paths import build_output_path
from .pdfops import PasswordIncorrectError, PdfToolError, inspect_pdf, unlock_pdf
from .signature import has_digital_signature

__all__ = [
    "LEVEL_LABELS",
    "LEVELS",
    "PasswordIncorrectError",
    "PdfToolError",
    "build_gs_args",
    "build_output_path",
    "compress_pdf",
    "format_size",
    "format_size_change",
    "has_digital_signature",
    "inspect_pdf",
    "load_config",
    "normalize_level",
    "unlock_pdf",
]
