import struct, sys
d = open(sys.argv[1], "rb").read()
off = 86
for i in range(5):
    b = d[off:off+40]
    f = struct.unpack("<IiiHHIIIIII", b)
    print(f[0], f[1], f[2], f[3], f[4], f[5], f[6])
    off = None
