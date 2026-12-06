"""Sample upload files, built in memory (no binary fixtures in the repo)."""

from __future__ import annotations

import struct
import zlib

MAX_UPLOAD_BYTES = 2 * 1024 * 1024


def pdf(size: int = 0) -> bytes:
    """A small PDF; pad it to `size` bytes for boundary tests."""
    body = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
    return body + b"%" * max(0, size - len(body))


def png() -> bytes:
    """A real 1x1 PNG image."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x0b\x3d\x91")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def jpeg() -> bytes:
    """Bytes with a JPEG signature (SOI + JFIF APP0 marker); the app checks magic bytes."""
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


def windows_executable() -> bytes:
    """Starts with 'MZ' like a Windows .exe. Uploaded as 'payslip.pdf' it must still be refused."""
    return b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + b"\x00" * 64
