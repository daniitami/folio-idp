"""Run media parsers in a fresh, bounded Windows job without database credentials."""
import base64
import ctypes as c
from ctypes import wintypes as w
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

SLOTS = threading.BoundedSemaphore(2)


class BasicLimits(c.Structure):
    _fields_ = [
        ("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
        ("min_working_set", c.c_size_t), ("max_working_set", c.c_size_t),
        ("processes", w.DWORD), ("affinity", c.c_size_t), ("priority", w.DWORD),
        ("scheduling", w.DWORD)]


class JobLimits(c.Structure):
    _fields_ = [("basic", BasicLimits), ("io", c.c_uint64 * 6),
                ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
                ("peak_process_memory", c.c_size_t), ("peak_job_memory", c.c_size_t)]


def run(data, mode, rotation, cleanup, language="eng"):
    if not SLOTS.acquire(timeout=5):
        raise RuntimeError("Media workers busy")
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    try:
        limits = JobLimits()
        # Kill the process tree on close, limit total memory and allow only OCR + Python.
        limits.basic.flags = 0x2000 | 0x200 | 0x8
        limits.basic.processes = 2
        limits.job_memory = 1024 ** 3
        if not job or not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)):
            raise c.WinError(c.get_last_error())
        env = {k: os.environ[k] for k in ("SystemRoot","TEMP","TMP","PATH","TESSERACT_CMD","LOCALAPPDATA")
               if k in os.environ}
        env["OMP_THREAD_LIMIT"] = "2"
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), mode,
                   str(rotation), str(int(cleanup)), language]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env,
                              creationflags=subprocess.CREATE_NO_WINDOW) as child:
            try:
                # The child waits for stdin before reading any untrusted bytes.
                if not kernel.AssignProcessToJobObject(job, w.HANDLE(int(child._handle))):
                    raise c.WinError(c.get_last_error())
                result, _ = child.communicate(data, timeout=300 if mode == "ocr" else 30)
            except BaseException:
                child.kill()
                kernel.TerminateJobObject(job, 1)
                raise
            if child.returncode:
                raise ValueError("Media processing failed")
        if mode == "preview":
            return result
        return [(base64.b64decode(jpg, validate=True), text, words)
                for jpg, text, words in json.loads(result)]
    finally:
        if job:
            kernel.CloseHandle(job)
        SLOTS.release()


def main(mode, rotation, cleanup, language):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pipeline import pages, prepare, recognize
    data = sys.stdin.buffer.read()
    results = []
    for page in pages(data):
        image = prepare(page, int(rotation), cleanup == "1")
        if mode == "preview":
            image.thumbnail((1400,1400))
            output = BytesIO()
            image.save(output, "JPEG", quality=92)
            sys.stdout.buffer.write(output.getvalue())
            return
        jpg, text, words = recognize(image, language)
        if len(text) > 100000 or len(words) > 20000:
            raise ValueError("Page text limit exceeded")
        results.append([base64.b64encode(jpg).decode(), text, words])
    sys.stdout.buffer.write(json.dumps(results).encode())


if __name__ == "__main__":
    main(*sys.argv[1:])
