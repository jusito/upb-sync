"""Fixed extension class of a source path for error lines; the name itself never leaves (D66, D74)."""

from urllib.parse import unquote

# Moodle group `audio` (`lib/classes/filetypes.php`): an embedded source with such an extension outside <video> is a
# file, not a video (plan moodle-coverage §6.3, D239)
AUDIO_EXTENSIONS = frozenset({"aac", "aif", "aiff", "aifc", "au", "flac", "m3u", "mp3", "m4a", "oga", "ogg", "wav",
                              "wma"})
CLASSES = {
    "pdf": ("pdf",),
    "html": ("html", "htm", "xhtml"),
    "text": ("txt", "md", "csv", "tex", "json", "xml"),
    "office": ("doc", "docx", "odt", "rtf", "xls", "xlsx", "ods", "ppt", "pptx", "odp"),
    "image": ("png", "jpg", "jpeg", "gif", "svg", "webp", "bmp", "tif", "tiff"),
    "video": ("mp4", "m4v", "mov", "mkv", "webm", "avi"),
    "audio": ("mp3", "m4a", "wav", "ogg", "flac", "aac"),
    "archive": ("zip", "tar", "gz", "tgz", "bz2", "xz", "7z", "rar"),
    "code": ("py", "java", "c", "h", "cpp", "js", "ts", "ipynb", "sh"),
}
_BY_EXTENSION = {e: k for k, extensions in CLASSES.items() for e in extensions}


def extension(path: str) -> str:
    """Lowercase extension of the last path segment, empty without one."""
    name = unquote(path.rsplit("/", 1)[-1])
    stem, dot, ext = name.rpartition(".")
    return ext.lower() if dot and stem else ""


def classify(path: str) -> str:
    ext = extension(path)
    return _BY_EXTENSION.get(ext, "other") if ext else "none"
