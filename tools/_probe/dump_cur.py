import struct, sys
d = open(sys.argv[1], "rb").read()
off = struct.unpack("<I", d[86:90])[0] if False else 86
b = d[86:86+40]
import binascii
print(binascii.hexlify(b).decode())
