"""Private macOS helper: only existing access, never show an authorization UI.

Secrets are returned to the parent over its private pipe, not via arguments,
logs, files or the model context. A missing ABI or failed UI guard aborts.
"""
from ctypes import (CDLL, POINTER, byref, c_char_p, c_int32, c_uint8,
                    c_uint32, c_void_p, string_at)
import os
import pwd
import sys

SERVICES = {"net.akari.notion.read", "net.akari.notion.write"}


def copy_existing(account, service, security):
    guard = security.SecKeychainSetUserInteractionAllowed
    guard.argtypes = [c_uint8]
    guard.restype = c_int32
    if guard(0) != 0:
        return 77, None

    read = security.SecKeychainFindGenericPassword
    read.argtypes = [c_void_p, c_uint32, c_char_p, c_uint32, c_char_p,
                     POINTER(c_uint32), POINTER(c_void_p), c_void_p]
    read.restype = c_int32
    release = security.SecKeychainItemFreeContent
    release.argtypes = [c_void_p, c_void_p]
    release.restype = c_int32
    length, data = c_uint32(), c_void_p()
    status = read(None, len(service), service, len(account), account,
                  byref(length), byref(data), None)
    if status != 0:
        return (44 if status == -25300 else 77), None
    try:
        return (0, string_at(data, length.value)) if data and 1 <= length.value <= 1024 else (77, None)
    finally:
        if data:
            release(None, data)


def main(argv):
    if sys.platform != "darwin" or len(argv) != 2 or argv[1] not in SERVICES:
        return 77
    try:
        account = pwd.getpwuid(os.getuid()).pw_name.encode()
        security = CDLL("/System/Library/Frameworks/Security.framework/Security")
        status, value = copy_existing(account, argv[1].encode(), security)
        if status == 0:
            sys.stdout.buffer.write(value)
        return status
    except (OSError, AttributeError, KeyError, ValueError):
        return 77


if __name__ == "__main__":
    sys.exit(main(sys.argv))
