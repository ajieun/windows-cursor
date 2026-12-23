# .cur packing / unpacking.
#
# Two frame encodings are supported:
#   * DIB (classic): 40-byte BITMAPINFOHEADER + bottom-up BGRA pixels + AND mask.
#   * PNG (Vista+):  a PNG-compressed RGBA image block (much smaller; Windows
#                    LoadCursorFromFile accepts it, verified on Win11).
#
# ICONDIRENTRY field order per Windows: dwBytesInRes (size) at bytes 8-11,
# dwImageOffset (absolute file offset) at bytes 12-15.
import io
import struct
import zlib

import numpy as np

PNG_SIG = b'\x89PNG\r\n\x1a\n'


def _mask_stride(w):
    return ((w + 31) // 32) * 4


def _image_size(w, h):
    return 40 + 4 * w * h + _mask_stride(w) * h


def _dib(w, h):
    return struct.pack('<IiiHHIIiiII', 40, w, 2 * h, 1, 32, 0,
                       4 * w * h + _mask_stride(w) * h, 0, 0, 0, 0)


def _dib_block(img):
    w, h = img['w'], img['h']
    data = img['data']
    out = bytearray(_dib(w, h))
    # Pixel plane: bottom-up BGRA rows (stride 4*w, already aligned).
    bgra = data[:, :, [2, 1, 0, 3]].astype(np.uint8)
    out += bgra[::-1].tobytes()
    # AND mask: 1 bit/pixel, MSB first, bottom-up, where alpha == 0.
    bits = (data[:, :, 3] == 0).astype(np.uint8)[::-1]
    pad_w = (32 - w % 32) % 32
    if pad_w:
        bits = np.concatenate([bits, np.zeros((h, pad_w), np.uint8)], axis=1)
    out += np.packbits(bits, axis=1, bitorder='big').tobytes()
    return bytes(out)


def _chunk(tag, data):
    return (struct.pack('>I', len(data)) + tag + data +
            struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))


def _png_block(img):
    rgba = np.ascontiguousarray(img['data'], dtype=np.uint8)
    h, w = rgba.shape[:2]
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # filter type 0 (None)
        raw += rgba[y].tobytes()
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (PNG_SIG + _chunk(b'IHDR', ihdr) +
            _chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + _chunk(b'IEND', b''))


def pack_cur(images, png=False):
    """images: list of dicts with w, h, hotX, hotY, data (HxW x 4 uint8 RGBA).
    When png=True each frame is PNG-compressed (smaller); otherwise 32bpp DIB."""
    n = len(images)
    blocks = [_png_block(img) if png else _dib_block(img) for img in images]

    out = bytearray()
    out += struct.pack('<HHH', 0, 2, n)
    pos = 6 + 16 * n
    offs = []
    for blk in blocks:
        offs.append((pos, len(blk)))
        pos += len(blk)
    for i, img in enumerate(images):
        w, h = img['w'], img['h']
        # Dimensions stored as 0 when they are 256.
        out += struct.pack('<BBBBHHII', w % 256, h % 256, 0, 0,
                           img['hotX'], img['hotY'], offs[i][1], offs[i][0])
    for blk in blocks:
        out += blk
    return bytes(out)


def _decode_png(data):
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    im = im.convert('RGBA')
    return np.array(im)  # top-down RGBA


def unpack_cur(buf):
    """Parse a .cur back into the same dict shape pack_cur consumes."""
    reserved, typ, n = struct.unpack('<HHH', buf[:6])
    if reserved != 0 or typ != 2:
        raise ValueError('not a .cur file')
    images = []
    for i in range(n):
        base = 6 + 16 * i
        wB, hB, _cc, _r, hotX, hotY, dwBytes, dwOffset = struct.unpack(
            '<BBBBHHII', buf[base:base + 16])
        w = 256 if wB == 0 else wB
        h = 256 if hB == 0 else hB

        # Standard layout: bytes 8-11 = size, bytes 12-15 = offset. Probe the
        # standard (offset,size) pair first, then the swapped pair for old files.
        found = None
        for o, size in ((dwOffset, dwBytes), (dwBytes, dwOffset)):
            if o < 0 or o + 8 > len(buf):
                continue
            if buf[o:o + 8] == PNG_SIG:
                found = ('png', o, size)
                break
            if o + 40 <= len(buf):
                try:
                    bi = struct.unpack('<IiiHH', buf[o:o + 16])
                except struct.error:
                    continue
                if bi[0] == 40 and bi[1] == w and bi[2] == 2 * h:
                    found = ('dib', o, size)
                    break
        if found is None:
            raise ValueError(f'image {i}: unexpected block (w={w}, h={h})')

        kind, o, size = found
        if kind == 'png':
            end = o + size if 0 < size <= len(buf) - o else len(buf)
            rgba = _decode_png(buf[o:end])
            images.append({'w': w, 'h': h, 'hotX': hotX, 'hotY': hotY,
                           'data': rgba, 'mask': b''})
            continue

        biSize, biW, biH, biPlanes, biBpp, _biComp, biSizeImage, *_rest = struct.unpack(
            '<IiiHHIIiiII', buf[o:o + 40])
        biClrUsed = _rest[2] if len(_rest) > 2 else 0
        if biBpp == 32:
            end = o + 40 + biSizeImage
            if end > len(buf):
                raise ValueError(f'image {i}: block exceeds file')
            body = buf[o + 40:end]
            pix = np.frombuffer(body[:4 * w * h], np.uint8).reshape(h, w, 4)
            rgba = pix[::-1, :, [2, 1, 0, 3]].copy()  # bottom-up BGRA -> top-down RGBA
            mask = body[4 * w * h:]
        elif biBpp == 8:
            n_pal = biClrUsed if biClrUsed > 0 else 256
            end = o + 40 + 4 * n_pal + w * h
            if end > len(buf):
                raise ValueError(f'image {i}: block exceeds file')
            body = buf[o + 40:end]
            pal = np.frombuffer(body[:4 * n_pal], np.uint8).reshape(n_pal, 4)
            idx = np.frombuffer(body[4 * n_pal:4 * n_pal + w * h], np.uint8)
            idx = idx.reshape(h, w)
            rgba = pal[idx[::-1]]
            mask = b''
        elif biBpp == 1:
            n_pal = 2
            stride = (w + 7) // 8
            end = o + 40 + 4 * n_pal + stride * h
            if end > len(buf):
                raise ValueError(f'image {i}: block exceeds file')
            body = buf[o + 40:end]
            pal = np.frombuffer(body[:4 * n_pal], np.uint8).reshape(n_pal, 4)
            bits = np.unpackbits(np.frombuffer(
                body[4 * n_pal:4 * n_pal + stride * h], np.uint8
            ).reshape(h, stride), axis=1, bitorder='big')[:, :w]
            idx = np.where(bits == 1, 1, 0)
            rgba = pal[idx[::-1]]
            mask = b''
        else:
            raise ValueError(f'image {i}: unsupported bpp {biBpp}')
        images.append({'w': w, 'h': h, 'hotX': hotX, 'hotY': hotY,
                       'data': rgba, 'mask': mask})
    return images
