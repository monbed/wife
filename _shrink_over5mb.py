import os, shutil
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKUP = os.path.join(ROOT, "_backup_over5mb")
TMPROOT = os.path.join(ROOT, "_shrink_tmp")
LIMIT  = 5 * 1024 * 1024      # Windows 5M = 5 MiB = 5,242,880 bytes
TARGET = 4_900_000            # small safety margin
EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")

os.makedirs(TMPROOT, exist_ok=True)


def find_big():
    out = []
    for dp, dns, fns in os.walk(ROOT):
        ap = os.path.abspath(dp)
        if ap.startswith(BACKUP) or ap.startswith(TMPROOT):
            continue
        for fn in fns:
            if fn.lower().endswith(EXTS):
                p = os.path.join(dp, fn)
                try:
                    s = os.path.getsize(p)
                except OSError:
                    continue
                if s > LIMIT:
                    out.append((s, p))
    out.sort(reverse=True)
    return out


def save_img(im, fmt, dst, **kw):
    info = im.info
    if info.get("icc_profile"):
        kw.setdefault("icc_profile", info["icc_profile"])
    if fmt in ("JPEG", "WEBP") and info.get("exif"):
        kw.setdefault("exif", info["exif"])
    im.save(dst, fmt, **kw)


def encode_try(im, fmt, dst, scale=1.0, **kw):
    work = im
    if scale < 1.0:
        w, h = im.size
        work = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    if os.path.exists(dst):
        os.remove(dst)
    save_img(work, fmt, dst, **kw)
    return os.path.getsize(dst)


def compress(path, size):
    tmp = os.path.join(TMPROOT, "t" + os.path.splitext(path)[1].lower())
    with Image.open(path) as im:
        fmt = (im.format or "").upper()
        im.load()
        orig = im.copy()
        orig.info = dict(im.info)
        dims = im.size
    final_scale = 1.0
    best_q = None
    got = None
    n = 0

    if fmt in ("JPEG", "MPO"):
        fmt = "JPEG"
        for q in (92, 90, 87, 84, 81, 78, 74, 70, 65, 60, 55, 50):
            try:
                n = encode_try(orig, "JPEG", tmp, 1.0, quality=q, optimize=True, progressive=True)
            except Exception:
                n = encode_try(orig, "JPEG", tmp, 1.0, quality=q, optimize=True)
            best_q = q
            if n <= TARGET:
                got = n
                break
        if got is None:
            got = n
    elif fmt == "PNG":
        got = encode_try(orig, "PNG", tmp, 1.0, optimize=True, compress_level=9)
        if got > TARGET:
            for scale in (0.92, 0.86, 0.80, 0.75, 0.70, 0.65):
                n = encode_try(orig, "PNG", tmp, scale, optimize=True, compress_level=9)
                if n <= TARGET:
                    got, final_scale = n, scale
                    break
                got = n
    elif fmt == "WEBP":
        for q in (90, 85, 80, 75, 70, 65, 60):
            n = encode_try(orig, "WEBP", tmp, 1.0, quality=q, method=4)
            best_q = q
            if n <= TARGET:
                got = n
                break
        if got is None:
            got = n
    else:
        got = encode_try(orig, fmt, tmp, 1.0)

    if got is None or got > TARGET:
        print("!! FAILED %.2f MB  %s" % ((got or 0) / 1048576, path))
        return None

    st = os.stat(path)
    rel = os.path.relpath(path, ROOT)
    bpath = os.path.join(BACKUP, rel)
    os.makedirs(os.path.dirname(bpath), exist_ok=True)
    if not os.path.exists(bpath):
        shutil.copy2(path, bpath)

    shutil.move(tmp, path)
    os.utime(path, (st.st_atime, st.st_mtime))

    with Image.open(path) as v:
        new_dims = v.size
        v.verify()

    detail = "fmt=%s" % fmt
    if best_q is not None:
        detail += " q=%s" % best_q
    if final_scale < 1.0:
        detail += " resize=%s" % final_scale
    print("OK %6.2f -> %5.2f MB [%s] %dx%d->%dx%d  %s"
          % (size / 1048576, got / 1048576, detail, dims[0], dims[1], new_dims[0], new_dims[1], rel))
    return got


big = find_big()
print("found %d images over 5 MiB (total %.1f MB)\n" % (len(big), sum(s for s, _ in big) / 1048576))
fails = 0
before = sum(s for s, _ in big)
after = 0
for s, p in big:
    try:
        r = compress(p, s)
        if r is None:
            fails += 1
        else:
            after += r
    except Exception as e:
        fails += 1
        print("ERROR %s: %s" % (p, e))
shutil.rmtree(TMPROOT, ignore_errors=True)
print("\n%d files: %.1f MB -> %.1f MB, failures: %d" % (len(big), before / 1048576, after / 1048576, fails))
