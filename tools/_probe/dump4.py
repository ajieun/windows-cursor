import sys
d = open(sys.argv[1], "rb").read()
for off in (86, 4230, 6582, 7654, 8470):
    b = d[off:off+40]
    print(off, b[:20].hex())
