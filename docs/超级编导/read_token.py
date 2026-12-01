import re, sys, json

p = r"C:\Users\14684\AppData\Roaming\超级编导\Partitions\view\Local Storage\leveldb\000003.log"
data = open(p, "rb").read()

idx = data.find("configToken".encode("utf-16-le"))
if idx < 0:
    idx = data.find(b"configToken")
print("idx:", idx)

# LevelDB log: 值紧跟在 key 之后，通常 1 字节编码 + 长度 + 明文
seg = data[idx: idx + 400]
print("RAW HEX:", seg[:120].hex())
for enc in ("utf-16-le", "utf-8"):
    try:
        t = seg.decode(enc, "ignore")
        cleaned = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in t)
        print(f"[{enc}] {cleaned[:200]}")
    except Exception as e:
        print(enc, e)
