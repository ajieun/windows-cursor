using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.IO;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace MouseCursorCustomizer;

/// <summary>One decoded image inside a .cur file, in top-down BGRA32.</summary>
public sealed class CurImage
{
    public int Width { get; init; }
    public int Height { get; init; }
    public int HotX { get; init; }
    public int HotY { get; init; }
    public byte[] Bgra { get; init; } = Array.Empty<byte>();

    public BitmapSource ToBitmap()
    {
        var bmp = BitmapSource.Create(
            Width, Height, 96, 96, PixelFormats.Bgra32, null, Bgra, Width * 4);
        bmp.Freeze();
        return bmp;
    }
}

/// <summary>
/// Decodes Windows .cur files (ICONDIR + ICONDIRENTRY + DIB blocks).
/// Supports 32bpp BI_RGB, 8bpp and 1bpp images, matching the packing
/// conventions used by tools/cur_pack.py.
/// </summary>
public static class CurParser
{
    public static List<CurImage> Load(string path)
    {
        byte[] buf = File.ReadAllBytes(path);
        return Parse(buf);
    }

    public static List<CurImage> Parse(byte[] buf)
    {
        if (buf.Length < 6)
            throw new InvalidDataException("文件太小，不是有效的 .cur");

        ushort reserved = ReadU16(buf, 0);
        ushort type = ReadU16(buf, 2);
        ushort count = ReadU16(buf, 4);
        if (reserved != 0 || type != 2)
            throw new InvalidDataException("不是有效的 .cur 文件（type!=2）");

        var images = new List<CurImage>(count);
        int pos = 6;
        for (int i = 0; i < count; i++, pos += 16)
        {
            if (pos + 16 > buf.Length)
                throw new InvalidDataException("条目越界");

            int w = buf[pos + 0];
            int h = buf[pos + 1];
            int hotX = ReadU16(buf, pos + 4);
            int hotY = ReadU16(buf, pos + 6);
            uint dwBytes = ReadU32(buf, pos + 8);   // dwBytesInRes (size)
            uint dwOffset = ReadU32(buf, pos + 12); // dwImageOffset
            w = w == 0 ? 256 : w;
            h = h == 0 ? 256 : h;

            // Probe standard (offset,size) first, then swapped for older files.
            int blockOff = -1, blockSize = 0; bool isPng = false;
            foreach (var (o, size) in new (long, long)[] { (dwOffset, dwBytes), (dwBytes, dwOffset) })
            {
                if (o < 0 || o + 8 > buf.Length) continue;
                int oi = (int)o;
                if (IsPng(buf, oi)) { blockOff = oi; blockSize = (int)size; isPng = true; break; }
                if (oi + 40 <= buf.Length)
                {
                    uint biSize = ReadU32(buf, oi);
                    int biW = (int)ReadU32(buf, oi + 4);
                    int biH = (int)ReadU32(buf, oi + 8);
                    if (biSize == 40 && biW == w && biH == 2 * h)
                    { blockOff = oi; blockSize = (int)size; break; }
                }
            }
            if (blockOff < 0)
                throw new InvalidDataException($"图像 {i}: 无法识别图像块 (w={w}, h={h})");

            images.Add(isPng
                ? DecodePng(buf, blockOff, blockSize, hotX, hotY)
                : DecodeDib(buf, blockOff, w, h, hotX, hotY));
        }
        return images;
    }

    private static bool IsPng(byte[] b, int o) =>
        o + 8 <= b.Length && b[o] == 0x89 && b[o + 1] == 0x50 && b[o + 2] == 0x4E &&
        b[o + 3] == 0x47 && b[o + 4] == 0x0D && b[o + 5] == 0x0A && b[o + 6] == 0x1A && b[o + 7] == 0x0A;

    private static CurImage DecodePng(byte[] buf, int o, int size, int hotX, int hotY)
    {
        int len = (size > 0 && o + size <= buf.Length) ? size : buf.Length - o;
        using var ms = new MemoryStream(buf, o, len, writable: false);
        var decoder = new PngBitmapDecoder(ms, BitmapCreateOptions.PreservePixelFormat,
                                           BitmapCacheOption.OnLoad);
        var frame = decoder.Frames[0];
        BitmapSource src = frame.Format == PixelFormats.Bgra32
            ? frame
            : new FormatConvertedBitmap(frame, PixelFormats.Bgra32, null, 0);
        int w = src.PixelWidth, h = src.PixelHeight;
        var bgra = new byte[w * h * 4];
        src.CopyPixels(bgra, w * 4, 0);
        return new CurImage { Width = w, Height = h, HotX = hotX, HotY = hotY, Bgra = bgra };
    }

    private static CurImage DecodeDib(byte[] buf, int o, int w, int h, int hotX, int hotY)
    {
        ushort bpp = ReadU16(buf, o + 14);
        uint biClrUsed = ReadU32(buf, o + 32);
        int body = o + 40;
        var bgra = new byte[w * h * 4];
        int maskOffset;

        switch (bpp)
        {
            case 32:
            {
                int n = 4 * w * h;
                if (body + n > buf.Length) throw new InvalidDataException("32bpp 数据越界");
                for (int y = 0; y < h; y++)
                {
                    int srcRow = body + (h - 1 - y) * w * 4; // bottom-up
                    int dstRow = y * w * 4;
                    Buffer.BlockCopy(buf, srcRow, bgra, dstRow, w * 4);
                }
                maskOffset = body + n;
                break;
            }
            case 8:
            {
                int nPal = biClrUsed > 0 ? (int)biClrUsed : 256;
                int palBytes = 4 * nPal;
                if (body + palBytes + w * h > buf.Length) throw new InvalidDataException("8bpp 数据越界");
                for (int y = 0; y < h; y++)
                {
                    int srcRow = body + palBytes + (h - 1 - y) * w;
                    int dstRow = y * w * 4;
                    for (int x = 0; x < w; x++)
                    {
                        int pi = srcRow + x;
                        int paletteEntry = body + buf[pi] * 4;
                        bgra[dstRow + x * 4 + 0] = buf[paletteEntry + 0]; // B
                        bgra[dstRow + x * 4 + 1] = buf[paletteEntry + 1]; // G
                        bgra[dstRow + x * 4 + 2] = buf[paletteEntry + 2]; // R
                        bgra[dstRow + x * 4 + 3] = 255;
                    }
                }
                maskOffset = body + palBytes + w * h;
                break;
            }
            case 1:
            {
                int stride = (w + 7) / 8;
                if (body + 8 + stride * h > buf.Length) throw new InvalidDataException("1bpp 数据越界");
                int palBase = body;
                for (int y = 0; y < h; y++)
                {
                    int srcRow = body + 8 + (h - 1 - y) * stride;
                    int dstRow = y * w * 4;
                    for (int x = 0; x < w; x++)
                    {
                        int bit = (buf[srcRow + (x >> 3)] >> (7 - (x & 7))) & 1;
                        int pe = palBase + bit * 4;
                        bgra[dstRow + x * 4 + 0] = buf[pe + 0];
                        bgra[dstRow + x * 4 + 1] = buf[pe + 1];
                        bgra[dstRow + x * 4 + 2] = buf[pe + 2];
                        bgra[dstRow + x * 4 + 3] = 255;
                    }
                }
                maskOffset = body + 8 + stride * h;
                break;
            }
            default:
                throw new InvalidDataException($"不支持的位深 {bpp}bpp");
        }

        ApplyMask(buf, maskOffset, w, h, bgra);

        return new CurImage { Width = w, Height = h, HotX = hotX, HotY = hotY, Bgra = bgra };
    }

    /// <summary>
    /// Applies the cursor AND mask: a set bit means "leave the screen", i.e.
    /// transparent. Rows are bottom-up, MSB-first, stride padded to 4 bytes.
    /// </summary>
    private static void ApplyMask(byte[] buf, int maskOffset, int w, int h, byte[] bgra)
    {
        int stride = ((w + 31) / 32) * 4;
        if (maskOffset < 0 || maskOffset + stride * h > buf.Length)
            return; // no usable mask; leave pixels as decoded

        for (int y = 0; y < h; y++)
        {
            int srcRow = maskOffset + (h - 1 - y) * stride; // bottom-up
            int dstRow = y * w * 4;
            for (int x = 0; x < w; x++)
            {
                int bit = (buf[srcRow + (x >> 3)] >> (7 - (x & 7))) & 1;
                if (bit == 1)
                    bgra[dstRow + x * 4 + 3] = 0; // transparent
            }
        }
    }

    private static ushort ReadU16(byte[] b, int o) => BinaryPrimitives.ReadUInt16LittleEndian(b.AsSpan(o, 2));
    private static uint ReadU32(byte[] b, int o) => BinaryPrimitives.ReadUInt32LittleEndian(b.AsSpan(o, 4));
}
