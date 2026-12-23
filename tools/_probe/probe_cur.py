import struct, sys
path = sys.argv[1]
d = open(path, "rb").read()
n = struct.unpack("<H", d[4:6])[0]
print("n=", n, "filelen", len(d))
for i in range(n):
    o = 6 + 16 * i
    w, h, c, r, hx, hy, isz, off = struct.unpack("<BBBBHHII", d[o:o+16])
    print(f"img{i}: w={w} h={h} colorCount={c} reserved={r} hot=({hx},{hy}) isz={isz} off={off}")
    b = d[off:off+40]
    vals = struct.unpack("<IiiHHIIIIII", b)
    print(f"  DIB: biSize={vals[0]} w={vals[1]} h={vals[2]} planes={vals[3]} bpp={vals[4]} comp={vals[5]} sizeImage={vals[6]} clrUsed={vals[8]} clrImportant={vals[9]}")
    stride = 4 * w
    payload = 40 + stride * abs(vals[2]) + ((w + 31) // 32) * 4 * abs(vals[2])
    print(f"  expected payload {payload}, isz {isz}")
