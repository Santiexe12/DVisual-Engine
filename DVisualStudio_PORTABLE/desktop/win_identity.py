"""Windows shell identity for D'Visual. No registry hacks, no third-party COM library.
Only GUI entrypoints and installer shortcuts use this module. The private Python
runtime remains unchanged. The stable AppUserModelID groups workspace and studios.
"""
from __future__ import annotations

import ctypes as c
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
APP_ID = "DVisualStudio.Desktop"
APP_NAME = "D’Visual Engine"
DISPLAY_STRING_ID = 101
HRESULT = c.c_int32
DWORD = c.c_uint32
VOIDP = c.c_void_p
WINFUNCTYPE = getattr(c, "WINFUNCTYPE", c.CFUNCTYPE)


class GUID(c.Structure):
    _fields_ = [("a", DWORD), ("b", c.c_uint16), ("c", c.c_uint16), ("d", c.c_ubyte * 8)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


class PROPERTYKEY(c.Structure):
    _fields_ = [("fmtid", GUID), ("pid", DWORD)]


class PROPVARIANT(c.Structure):
    # PROPVARIANT's union occupies two pointers on x64. The first pointer is
    # the LPWSTR for a VT_LPWSTR value. Keep the full ABI allocation.
    _fields_ = [("vt", c.c_uint16), ("reserved1", c.c_uint16),
                ("reserved2", c.c_uint16), ("reserved3", c.c_uint16),
                ("ptr", VOIDP), ("extra", VOIDP)]


FMTID_APP = GUID.parse("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3")
IID_STORE = GUID.parse("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
CLSID_LINK = GUID.parse("00021401-0000-0000-c000-000000000046")
IID_LINK = GUID.parse("000214f9-0000-0000-c000-000000000046")
IID_PERSIST = GUID.parse("0000010b-0000-0000-c000-000000000046")
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, ID = (
    PROPERTYKEY(FMTID_APP, i) for i in (2, 3, 4, 5))
VT_LPWSTR = 31
RPC_E_CHANGED_MODE = -2147417850


def _dll(name):
    if os.name != "nt":
        raise OSError("Windows shell identity is only available on Windows")
    return c.WinDLL(name, use_last_error=True)


def _api(library, name, restype, *argtypes):
    fn = getattr(_dll(library), name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


def _checked(hr, action):
    if hr < 0:
        raise OSError(f"{action}: HRESULT 0x{hr & 0xffffffff:08X}")
    return hr


@contextmanager
def _com():
    hr = _api("ole32", "CoInitializeEx", HRESULT, VOIDP, DWORD)(None, 2)
    # Qt/Tk or a COM caller may have already initialized another apartment.
    if hr != RPC_E_CHANGED_MODE:
        _checked(hr, "CoInitializeEx")
    try:
        yield
    finally:
        if hr >= 0:
            _api("ole32", "CoUninitialize", None)()


def _method(obj, slot, result, *args):
    if not obj or not obj.value:
        raise OSError("COM pointer is null")
    table = c.cast(obj, c.POINTER(c.POINTER(VOIDP))).contents
    return WINFUNCTYPE(result, VOIDP, *args)(table[slot])


def _release(obj):
    if obj and obj.value:
        _method(obj, 2, DWORD)(obj)


@contextmanager
def _owned(obj):
    try:
        yield obj
    finally:
        _release(obj)


def _query(obj, iid):
    result = VOIDP()
    _checked(_method(obj, 0, HRESULT, c.POINTER(GUID), c.POINTER(VOIDP))(
        obj, c.byref(iid), c.byref(result)), "QueryInterface")
    return result


def _property_set(store, key, text):
    buffer = c.create_unicode_buffer(str(text))
    value = PROPVARIANT()
    value.vt = VT_LPWSTR
    value.ptr = c.cast(buffer, VOIDP)
    # SetValue copies the input; Python owns this buffer. No PropVariantClear
    # on the input (it was not allocated with CoTaskMemAlloc).
    _checked(_method(store, 6, HRESULT, c.POINTER(PROPERTYKEY), c.POINTER(PROPVARIANT))(
        store, c.byref(key), c.byref(value)), f"IPropertyStore.SetValue({key.pid})")


def _property_get(store, key):
    value = PROPVARIANT()
    _checked(_method(store, 5, HRESULT, c.POINTER(PROPERTYKEY), c.POINTER(PROPVARIANT))(
        store, c.byref(key), c.byref(value)), f"IPropertyStore.GetValue({key.pid})")
    try:
        if value.vt not in (VT_LPWSTR, 8) or not value.ptr:
            return None
        return c.wstring_at(value.ptr)
    finally:
        _api("ole32", "PropVariantClear", HRESULT, c.POINTER(PROPVARIANT))(c.byref(value))


def executable(root=ROOT):
    target = Path(root).resolve() / "DVisualStudio.exe"
    if not target.is_file():
        raise FileNotFoundError(target)
    return target


def shell_properties(root=ROOT):
    exe = executable(root)
    # The actual GUI launcher, not pythonw.exe or the internal entry script.
    return ((RELAUNCH_COMMAND, f'"{exe}"'),
            (RELAUNCH_ICON, f"@{exe},-1"),
            (RELAUNCH_NAME, f"@{exe},-{DISPLAY_STRING_ID}"),
            (ID, APP_ID))


def set_process_identity():
    if os.name != "nt":
        return
    fn = _api("shell32", "SetCurrentProcessExplicitAppUserModelID", HRESULT, c.c_wchar_p)
    _checked(fn(APP_ID), "SetCurrentProcessExplicitAppUserModelID")


def process_identity():
    value = VOIDP()
    _checked(_api("shell32", "GetCurrentProcessExplicitAppUserModelID", HRESULT,
                  c.POINTER(VOIDP))(c.byref(value)), "GetCurrentProcessExplicitAppUserModelID")
    try:
        return c.wstring_at(value.value) if value.value else None
    finally:
        if value.value:
            _api("ole32", "CoTaskMemFree", None, VOIDP)(value)


def _window_store(hwnd):
    if not hwnd:
        raise ValueError("Window handle is missing")
    result = VOIDP()
    _checked(_api("shell32", "SHGetPropertyStoreForWindow", HRESULT, VOIDP, c.POINTER(GUID),
                  c.POINTER(VOIDP))(VOIDP(int(hwnd)), c.byref(IID_STORE), c.byref(result)),
             "SHGetPropertyStoreForWindow")
    return result


def bind_window(hwnd, root=ROOT, verify=False):
    """Assign relaunch properties before setting the HWND's AppID."""
    if os.name != "nt":
        return
    props = shell_properties(root)
    with _com(), _owned(_window_store(hwnd)) as store:
        for key, value in props:
            _property_set(store, key, value)
        # Window property stores apply immediately; Commit is not needed.
        if verify:
            for key, expected in props:
                actual = _property_get(store, key)
                if actual != expected:
                    raise OSError(f"Window property {key.pid}: {actual!r} != {expected!r}")


def verify_window(hwnd, root=ROOT):
    with _com(), _owned(_window_store(hwnd)) as store:
        for key, expected in shell_properties(root):
            if _property_get(store, key) != expected:
                raise OSError(f"Window property {key.pid} not retained")


def safe_process_identity():
    try:
        set_process_identity()
    except OSError:
        logging.exception("DVisual: unable to register Windows process identity")


def safe_bind_window(hwnd):
    try:
        bind_window(hwnd)
    except (OSError, ValueError):
        logging.exception("DVisual: unable to register Windows window identity")


def safe_bind_tk(root):
    if os.name != "nt":
        return
    try:
        root.update_idletasks()
        child = root.winfo_id()
        # Tk's winfo_id is the inner HWND; Explorer tracks its outer wrapper.
        outer = _api("user32", "GetAncestor", VOIDP, VOIDP, DWORD)(VOIDP(child), 2)
        bind_window(outer or child)
    except (OSError, ValueError):
        logging.exception("DVisual: unable to register classic Windows window identity")


def _new_link():
    obj = VOIDP()
    _checked(_api("ole32", "CoCreateInstance", HRESULT, c.POINTER(GUID), VOIDP, DWORD,
                  c.POINTER(GUID), c.POINTER(VOIDP))(
        c.byref(CLSID_LINK), None, 1, c.byref(IID_LINK), c.byref(obj)),
        "CoCreateInstance(ShellLink)")
    return obj


def _set_link_text(link, slot, value):
    _checked(_method(link, slot, HRESULT, c.c_wchar_p)(link, str(value)),
             f"IShellLink.Set({slot})")


def create_shortcut(path, root=ROOT):
    """Write a new branded shortcut with the real executable and matching ID.
    Stage alongside destination and replace only after persistence/readback.
    """
    path = Path(path)
    target = executable(root)
    if path.suffix.lower() != ".lnk" or not path.parent.is_dir():
        raise ValueError("Invalid shortcut destination")
    temp = path.with_name(f".dvisual-{uuid.uuid4().hex}.lnk")
    try:
        with _com(), _owned(_new_link()) as link:
            _set_link_text(link, 20, target)              # SetPath
            _set_link_text(link, 9, target.parent)       # SetWorkingDirectory
            _set_link_text(link, 11, "")                 # SetArguments
            _set_link_text(link, 7, APP_NAME)            # SetDescription
            _checked(_method(link, 17, HRESULT, c.c_wchar_p, c.c_int)(
                link, str(target), 0), "IShellLink.SetIconLocation")
            with _owned(_query(link, IID_STORE)) as store:
                _property_set(store, ID, APP_ID)
                _checked(_method(store, 7, HRESULT)(store), "IPropertyStore.Commit")
            with _owned(_query(link, IID_PERSIST)) as persist:
                # IPersistFile::Save is slot 6, hresult, path, BOOL.
                _checked(_method(persist, 6, HRESULT, c.c_wchar_p, c.c_int)(
                    persist, str(temp), 1), "IPersistFile.Save")
        verify_shortcut(temp, root)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _link_text(link, slot):
    buf = c.create_unicode_buffer(32768)
    _checked(_method(link, slot, HRESULT, c.c_wchar_p, c.c_int)(
        link, buf, len(buf)), f"IShellLink.Get({slot})")
    return buf.value


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def verify_shortcut(path, root=ROOT):
    target = executable(root)
    with _com(), _owned(_new_link()) as link:
        with _owned(_query(link, IID_PERSIST)) as persist:
            _checked(_method(persist, 5, HRESULT, c.c_wchar_p, DWORD)(
                persist, str(path), 0), "IPersistFile.Load")
        with _owned(_query(link, IID_STORE)) as store:
            if _property_get(store, ID) != APP_ID:
                raise OSError("Shortcut AppUserModelID not retained")
        buf = c.create_unicode_buffer(32768)
        _checked(_method(link, 3, HRESULT, c.c_wchar_p, c.c_int, VOIDP, DWORD)(
            link, buf, len(buf), None, 4), "IShellLink.GetPath")
        if not _same_path(buf.value, target):
            raise OSError(f"Unexpected shortcut target: {buf.value!r}")
        if not _same_path(_link_text(link, 8), target.parent) or _link_text(link, 10):
            raise OSError("Unexpected shortcut working directory or arguments")
        icon = c.create_unicode_buffer(32768)
        index = c.c_int()
        _checked(_method(link, 16, HRESULT, c.c_wchar_p, c.c_int, c.POINTER(c.c_int))(
            link, icon, len(icon), c.byref(index)), "IShellLink.GetIconLocation")
        if not _same_path(icon.value, target) or index.value != 0:
            raise OSError("Shortcut icon does not point to DVisualStudio.exe")


def verify_display_resource(root=ROOT):
    indirect = shell_properties(root)[2][1]
    buf = c.create_unicode_buffer(512)
    _checked(_api("shlwapi", "SHLoadIndirectString", HRESULT, c.c_wchar_p,
                  c.c_wchar_p, c.c_uint, VOIDP)(indirect, buf, len(buf), None),
             "SHLoadIndirectString")
    if buf.value != APP_NAME:
        raise OSError(f"Unexpected taskbar display name: {buf.value!r}")
    verify_executable_icon(executable(root))


def verify_executable_icon(path):
    """Use the same zero-based icon index as the installed .lnk.
    Query sizes separately: ExtractIconExW can count both icon handles
    if both output buffers are supplied.
    """
    extract = _api("shell32", "ExtractIconExW", c.c_uint, c.c_wchar_p, c.c_int,
                   c.POINTER(VOIDP), c.POINTER(VOIDP), c.c_uint)
    destroy = _api("user32", "DestroyIcon", c.c_int, VOIDP)
    for large in (True, False):
        icon = VOIDP()
        c.set_last_error(0)
        count = extract(str(path), 0, c.byref(icon) if large else None,
                        None if large else c.byref(icon), 1)
        error = c.get_last_error()
        try:
            if count in (0, 0xffffffff) or not icon.value:
                raise OSError(
                    f"DVisual icon resource could not be extracted: {Path(path).name} "
                    f"size={'large' if large else 'small'}, count={count}, "
                    f"handle={bool(icon.value)}, WinError={error}")
        finally:
            if icon.value:
                destroy(icon)



if __name__ == "__main__":
    import argparse
    import sys
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    p = argparse.ArgumentParser()
    p.add_argument("--shortcut", type=Path, required=True)
    p.add_argument("--root", type=Path, default=ROOT)
    args = p.parse_args()
    create_shortcut(args.shortcut, args.root)
    print(f"Shortcut verified: {args.shortcut}")
