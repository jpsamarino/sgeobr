import re
import unicodedata

ACCENT_MAP = {
    ord("á"): "a",
    ord("à"): "a",
    ord("â"): "a",
    ord("ã"): "a",
    ord("ä"): "a",
    ord("é"): "e",
    ord("è"): "e",
    ord("ê"): "e",
    ord("ë"): "e",
    ord("í"): "i",
    ord("ì"): "i",
    ord("î"): "i",
    ord("ï"): "i",
    ord("ó"): "o",
    ord("ò"): "o",
    ord("ô"): "o",
    ord("õ"): "o",
    ord("ö"): "o",
    ord("ú"): "u",
    ord("ù"): "u",
    ord("û"): "u",
    ord("ü"): "u",
    ord("ç"): "c",
    ord("ñ"): "n",
    ord("Á"): "A",
    ord("À"): "A",
    ord("Â"): "A",
    ord("Ã"): "A",
    ord("Ä"): "A",
    ord("É"): "E",
    ord("È"): "E",
    ord("Ê"): "E",
    ord("Ë"): "E",
    ord("Í"): "I",
    ord("Ì"): "I",
    ord("Î"): "I",
    ord("Ï"): "I",
    ord("Ó"): "O",
    ord("Ò"): "O",
    ord("Ô"): "O",
    ord("Õ"): "O",
    ord("Ö"): "O",
    ord("Ú"): "U",
    ord("Ù"): "U",
    ord("Û"): "U",
    ord("Ü"): "U",
    ord("Ç"): "C",
    ord("Ñ"): "N",
}

NUMBER_PREFIX_REGEX = re.compile(
    r"\b(?:[nN]\.?[º°]\.?|[nN][oO]\.|\b[nN]\.)\s*(?=\d)|\b[nN]\.?[º°]\.?\s*"
)
CLEAN_NON_ALPHANUM_REGEX = re.compile(r"[^A-Z0-9\s]")
WHITESPACE_REGEX = re.compile(r"\s+")
RE_TRAILING_SN = re.compile(r"\s+(?:S/N|S\s*N|S\s*/\s*N)\.?$", re.IGNORECASE)


def sanitize_street_name(street: str | None) -> str:
    """Sanitize raw street name by stripping post-comma building/neighborhood data and trailing s/n."""
    if not street:
        return ""
    s = street.strip()
    if "," in s:
        s = s.split(",")[0].strip()
    return RE_TRAILING_SN.sub("", s).strip()


def text_to_ascii(text: str | None) -> str:
    """Fast ASCII conversion replacing accented characters."""
    if not text:
        return ""
    translated = text.translate(ACCENT_MAP)
    normalized = unicodedata.normalize("NFKD", translated)
    return "".join(c for c in normalized if not unicodedata.combining(c))


def normalize_text(text: str | None) -> str:
    """Normalize text to uppercase ASCII, removing punctuation and multiple spaces."""
    if not text:
        return ""
    cleaned_text = NUMBER_PREFIX_REGEX.sub(" ", text)
    ascii_text = text_to_ascii(cleaned_text).upper()
    cleaned = CLEAN_NON_ALPHANUM_REGEX.sub(" ", ascii_text)
    return WHITESPACE_REGEX.sub(" ", cleaned).strip()
