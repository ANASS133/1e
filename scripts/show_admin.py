"""Display only this app's initial, user-protected Windows preview password."""

import ctypes
import sys
from pathlib import Path

path = Path(__file__).resolve().parents[1] / ".local" / "admin.dpapi"
if sys.platform != "win32" or not path.is_file():
    raise SystemExit("Use the password from setup.py or run scripts/reset_admin.py.")


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


encrypted = bytes.fromhex(path.read_text(encoding="ascii").strip())
buf = ctypes.create_string_buffer(encrypted)
source = Blob(len(encrypted), ctypes.addressof(buf))
result = Blob()
if not ctypes.windll.crypt32.CryptUnprotectData(
    ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
):
    raise SystemExit("This local preview was initialized under a different account.")
try:
    print(ctypes.string_at(result.data, result.size).decode("utf-16-le"))
finally:
    ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))
