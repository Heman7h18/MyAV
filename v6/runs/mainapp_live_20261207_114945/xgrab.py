#!/usr/bin/env python3
"""Grab one X11 window (by id) through XGetImage (works under XWayland where a root grab fails).  xgrab.py 0xWIN OUT.png"""
import ctypes, ctypes.util, sys
from PIL import Image

x = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11"))
x.XOpenDisplay.restype = ctypes.c_void_p
x.XOpenDisplay.argtypes = [ctypes.c_char_p]


class XWindowAttributes(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("border_width", ctypes.c_int), ("depth", ctypes.c_int), ("visual", ctypes.c_void_p),
                ("root", ctypes.c_ulong), ("pad", ctypes.c_byte * 256)]


class XImage(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int), ("format", ctypes.c_int),
                ("data", ctypes.POINTER(ctypes.c_ubyte)), ("byte_order", ctypes.c_int), ("bitmap_unit", ctypes.c_int),
                ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int), ("depth", ctypes.c_int),
                ("bytes_per_line", ctypes.c_int), ("bits_per_pixel", ctypes.c_int)]


x.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XWindowAttributes)]
x.XGetImage.restype = ctypes.POINTER(XImage)
x.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
                        ctypes.c_ulong, ctypes.c_int]
d = x.XOpenDisplay(None)
if not d:
    sys.exit("no display")
win = int(sys.argv[1], 16)
a = XWindowAttributes()
x.XGetWindowAttributes(d, win, ctypes.byref(a))
img = x.XGetImage(d, win, 0, 0, a.width, a.height, 0xFFFFFFFF, 2)
if not img:
    sys.exit("XGetImage failed")
im = img.contents
buf = ctypes.string_at(im.data, im.bytes_per_line * im.height)
Image.frombuffer("RGBX", (im.width, im.height), buf, "raw", "BGRX", im.bytes_per_line, 1).convert("RGB").save(sys.argv[2])
print(sys.argv[2], im.width, im.height)
