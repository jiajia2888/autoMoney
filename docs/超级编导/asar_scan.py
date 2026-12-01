import struct, json, sys, os

ASAR = r"C:\Users\14684\AppData\Local\SuperDir\resources\app.asar"

with open(ASAR, "rb") as f:
    head = f.read(16)
    # asar: uint32 size(4)=4, uint32 headerSize, uint32 payloadSize, uint32 jsonLen
    _, header_size, _, json_len = struct.unpack("<IIII", head)
    f.seek(16)
    raw = f.read(json_len)
    header = json.loads(raw.decode("utf-8", "replace"))

base = 8 + header_size  # offset of data section

entries = []  # (path, size, offset)

def walk(node, prefix):
    for name, info in node.get("files", {}).items():
        p = prefix + "/" + name
        if "files" in info:
            walk(info, p)
        else:
            entries.append((p, info.get("size", 0), info.get("offset")))

walk(header, "")
print("TOTAL FILES:", len(entries))
print("DATA BASE:", base)

# 打印顶层及二级目录汇总
from collections import defaultdict
dirs = defaultdict(lambda: [0, 0])
for p, s, o in entries:
    parts = p.strip("/").split("/")
    key = "/".join(parts[:2]) if len(parts) > 1 else parts[0]
    dirs[key][0] += 1
    dirs[key][1] += s
for k in sorted(dirs, key=lambda x: -dirs[x][1])[:60]:
    print(f"{dirs[k][1]/1048576:9.2f} MB  {dirs[k][0]:6d} files  {k}")

with open(r"C:\Users\14684\WorkBuddy\超级编导\asar_list.txt", "w", encoding="utf-8") as f:
    for p, s, o in entries:
        f.write(f"{s}\t{p}\n")
