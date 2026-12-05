"""用 Windows API 的共享读模式复制被占用的文件（绕过 Chromium 的独占锁）。"""
import ctypes
import sys
from ctypes import wintypes

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_DELETE = 0x00000004
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
CreateFileW = kernel32.CreateFileW
CreateFileW.restype = wintypes.HANDLE
CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
ReadFile = kernel32.ReadFile
ReadFile.restype = wintypes.BOOL
ReadFile.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
]
CloseHandle = kernel32.CloseHandle
CloseHandle.restype = wintypes.BOOL
CloseHandle.argtypes = [wintypes.HANDLE]


def shared_copy(src: str, dst: str) -> int:
    """共享读复制；返回写入字节数。-1 表示失败。"""
    h = CreateFileW(
        src, GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None, OPEN_EXISTING, 0, None,
    )
    if h == INVALID_HANDLE_VALUE:
        return -1
    total = 0
    try:
        buf = ctypes.create_string_buffer(1 << 20)
        read = wintypes.DWORD(0)
        with open(dst, "wb") as f:
            while True:
                ok = ReadFile(h, buf, len(buf), ctypes.byref(read), None)
                if not ok or read.value == 0:
                    break
                f.write(buf.raw[: read.value])
                total += read.value
    finally:
        CloseHandle(h)
    return total


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    n = shared_copy(src, dst)
    if n < 0:
        print(f"FAIL 无法打开（可能被独占锁定）: {src}")
        sys.exit(1)
    print(f"OK {n} bytes -> {dst}")
