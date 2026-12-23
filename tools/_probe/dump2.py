import struct, sys
d = open(sys.argv[1], "rb").read()
for i in range(5):
    o = 6 + 16 * i
    w, h, c, r, hx, hy, isz, off = struct.unpack("<BBBBHHII", d[o:o+16])
    b = d[off:off+40]
    f = struct.unpack("<IiiHHIIIIII", b)
    print(f"w={w} h={h} isz={isz} off={off}")
    print(f"  biSize={f[0]} biWidth={f[1]} biHeight={f[2]} planes={f[3]} bpp={f[4]} comp={f[5]} sizeImage={f[6]} xppm={f[7]} yppm={f[8]} clrUsed={f[9]} clrImportant={f[10]}")
