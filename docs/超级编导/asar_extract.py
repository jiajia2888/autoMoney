import struct, json, os, sys

ASAR = r"C:\Users\14684\AppData\Local\SuperDir\resources\app.asar"
OUT = r"C:\Users\14684\WorkBuddy\超级编导\_extract"

with open(ASAR, "rb") as f:
    _, header_size, _, json_len = struct.unpack("<IIII", f.read(16))
    header = json.loads(f.read(json_len).decode("utf-8", "replace"))

base = 8 + header_size

def find(node, target):
    """target like '/main/mainApi.js'"""
    parts = [p for p in target.strip("/").split("/") if p]
    cur = node
    for p in parts:
        if "files" not in cur or p not in cur["files"]:
            return None
        cur = cur["files"][p]
    return cur

def extract(target, dest):
    info = find(header, target)
    if not info or "offset" not in info:
        print("MISS", target)
        return
    off = base + int(info["offset"])
    size = int(info["size"])
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(ASAR, "rb") as f:
        f.seek(off)
        data = f.read(size)
    with open(dest, "wb") as o:
        o.write(data)
    print(f"OK {size:9d} {target}")

if __name__ == "__main__":
    files = sys.argv[1:]
    for t in files:
        extract(t, os.path.join(OUT, t.strip("/").replace("/", os.sep)))
