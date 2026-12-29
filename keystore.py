"""Where the Gemini key is kept: the Keychain on a Mac, a DPAPI-encrypted file on Windows."""
import subprocess, sys
from pathlib import Path

def save(key, folder):
    if sys.platform == "win32":
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "gemini.key").write_bytes(_dpapi("CryptProtectData", key.encode()))
    else:  # through stdin, so the key never appears in the process list
        subprocess.run(["security", "-i"], input=f'add-generic-password -U -s movie-dub -a gemini -w "{key}"\n',
                       text=True, capture_output=True, check=True)

def load(folder):
    """The saved key, or an empty string."""
    if sys.platform == "win32":
        try:
            return _dpapi("CryptUnprotectData", (Path(folder) / "gemini.key").read_bytes()).decode()
        except (OSError, ValueError):
            return ""
    return subprocess.run(["security", "find-generic-password", "-s", "movie-dub", "-a", "gemini", "-w"],
                          capture_output=True, text=True).stdout.strip()

def _dpapi(name, data):
    """Encrypt or decrypt so that only this Windows user can read it."""
    import ctypes
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]
    source = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect the key.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)
