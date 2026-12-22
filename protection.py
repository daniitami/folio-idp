"""Windows current-user Data Protection API. Never enable machine-wide decryption."""
import ctypes as c
import os
from pathlib import Path
import tempfile


class Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


def _dpapi(value, purpose, decrypt):
    value = bytes(value)
    entropy = ("Folio/v1/" + purpose).encode()
    payload = c.create_string_buffer(value)
    context = c.create_string_buffer(entropy)
    inp = Blob(len(value), c.addressof(payload))
    scope = Blob(len(entropy), c.addressof(context))
    out = Blob()
    api = c.WinDLL("crypt32", use_last_error=True)
    operation = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not operation(c.byref(inp), None, c.byref(scope), None, None, 1, c.byref(out)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(out.data, out.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(out.data))


def seal(value, purpose):
    return _dpapi(value, purpose, False)


def unseal(value, purpose):
    return _dpapi(value, purpose, True)


def write_private(path, data, purpose):
    protected = seal(data, purpose)
    if unseal(protected, purpose) != data:
        raise RuntimeError("Windows failed to verify the protected data")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(protected)
        output.flush()
        os.fsync(output.fileno())
    Path(output.name).replace(path)


def scan(data, filename):
    """Block detections, policy denials and scanner failures before parsing."""
    api = c.WinDLL("amsi", use_last_error=True)
    context = c.c_void_p()
    if api.AmsiInitialize("Folio", c.byref(context)) != 0:
        raise OSError("Windows antimalware service unavailable")
    try:
        result = c.c_uint32()
        status = api.AmsiScanBuffer(context, c.c_char_p(data), len(data), filename, None,
                                    c.byref(result))
        if status != 0:
            raise OSError("Windows antimalware scan failed")
        if result.value >= 0x4000:
            raise ValueError("Windows blocked this document")
    finally:
        api.AmsiUninitialize(context)
