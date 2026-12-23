import sys
d = open(sys.argv[1], "rb").read()
b = d[86:126]
for i in range(0, 40, 4):
    print(i, list(b[i:i+4]), b[i:i+4].hex())
