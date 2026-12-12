"""Minimal Windows token/ACL checks for private database copies and backups."""

import ctypes
from ctypes import wintypes as w
from pathlib import Path

k = ctypes.WinDLL("kernel32", use_last_error=True)
a = ctypes.WinDLL("advapi32", use_last_error=True)


def signature(dll, name, args, result=w.BOOL):
    function = getattr(dll, name)
    function.argtypes, function.restype = args, result
    return function


signature(k, "GetCurrentProcess", [], w.HANDLE)
signature(k, "CloseHandle", [w.HANDLE])
signature(k, "LocalFree", [ctypes.c_void_p], ctypes.c_void_p)
signature(a, "OpenProcessToken", [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)])
signature(a, "GetTokenInformation", [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)])
signature(a, "ConvertSidToStringSidW", [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)])
signature(a, "GetNamedSecurityInfoW", [w.LPWSTR, ctypes.c_int, w.DWORD, ctypes.POINTER(ctypes.c_void_p),
          ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], w.DWORD)
signature(a, "GetSecurityDescriptorControl", [ctypes.c_void_p, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD)])
signature(a, "GetAclInformation", [ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_int])
signature(a, "GetAce", [ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p)])
signature(a, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
          [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.ULONG)])
signature(a, "GetSecurityDescriptorOwner",
          [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)])
signature(a, "GetSecurityDescriptorDacl",
          [ctypes.c_void_p, ctypes.POINTER(w.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)])
signature(a, "SetNamedSecurityInfoW",
          [w.LPWSTR, ctypes.c_int, w.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], w.DWORD)


def sid_string(pointer):
    value = w.LPWSTR()
    if not a.ConvertSidToStringSidW(pointer, ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return value.value
    finally:
        k.LocalFree(ctypes.cast(value, ctypes.c_void_p))


def user_sid():
    token = w.HANDLE()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = w.DWORD()
        a.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not a.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        output = w.LPWSTR()
        if not a.ConvertSidToStringSidW(sid, ctypes.byref(output)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return output.value
        finally:
            k.LocalFree(ctypes.cast(output, ctypes.c_void_p))
    finally:
        k.CloseHandle(token)


def protect_created_directory(root):
    """Protect a directory just created by this caller, before copying private data."""
    root = Path(root)
    if not root.is_dir() or root.lstat().st_file_attributes & 0x400:
        raise ValueError("Private root must be a real private directory")
    sid = user_sid()
    # Replace the entire new root's DACL: inherited-only removal would leave
    # explicit grants supplied by an elevated token or temporary-directory API.
    descriptor, owner, dacl = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    if not a.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"O:{sid}D:P(A;OICI;FA;;;{sid})", 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        defaulted, present = w.BOOL(), w.BOOL()
        if (not a.GetSecurityDescriptorOwner(descriptor, ctypes.byref(owner), ctypes.byref(defaulted))
                or not a.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted))):
            raise ctypes.WinError(ctypes.get_last_error())
        if not owner or not present.value or not dacl:
            raise ValueError("Invalid private directory descriptor")
        error = a.SetNamedSecurityInfoW(str(root), 1, 0x80000000 | 1 | 4, owner, None, dacl, None)
        if error:
            raise ctypes.WinError(error)
    finally:
        k.LocalFree(descriptor)
    private_directory(root)


def private_directory(root):
    root = Path(root)
    if not root.is_dir() or root.lstat().st_file_attributes & 0x400:
        raise ValueError("Private root must be a real private directory")
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    error = a.GetNamedSecurityInfoW(str(root), 1, 1 | 4, ctypes.byref(owner), None,
                                  ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if error:
        raise ctypes.WinError(error)
    try:
        expected = user_sid()
        control, revision = w.WORD(), w.DWORD()
        if not a.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise ctypes.WinError(ctypes.get_last_error())
        if sid_string(owner) != expected or not control.value & 0x1000 or not dacl:
            raise ValueError("Private directory owner/protection invalid")
        details = (w.DWORD * 3)()
        if not a.GetAclInformation(dacl, details, ctypes.sizeof(details), 2) or details[0] != 1:
            raise ValueError("Private directory ACL is not current-user-only")
        ace = ctypes.c_void_p()
        if not a.GetAce(dacl, 0, ctypes.byref(ace)):
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.c_ubyte.from_address(ace.value).value != 0 or sid_string(ace.value + 8) != expected:
            raise ValueError("Private directory grants another principal access")
    finally:
        k.LocalFree(descriptor)
