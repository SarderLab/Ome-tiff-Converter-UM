#!/usr/bin/env python3
"""
Pre-processor for the OME-TIFF converter (does NOT change the converter).

From one slide (.svs) and its annotation file (.xml or .json, DSA/HistomicsUI format) it writes,
FACTOR times smaller than the full slide (4 by default):
  default (one image):
    <name>_combined.ome.tif  channels Red, Green, Blue (the slide), then one mask per class (0 / 255)
  with --separate (two images of exactly the same size):
    <name>_rgb.ome.tif       the slide image (RGB)
    <name>_masks.ome.tif     one channel per class, values 0 / 255
  and in both cases:
    <name>_channels.csv      "Channel,Marker" list in the same order as the channels of the mask/combined image

These are then run through the converter as they are.
Usage:
  python masks_prep.py --svs slide.svs --xml slide.xml --out folder [--classes classes.csv] [--factor 4] [--separate]
  python masks_prep.py --check file.ome.tiff      (prints shape + channel names)
"""
import argparse, csv, json, math, os, sys
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image, ImageDraw

def load_classes(path, layer_names):
    """Channel list as [(channel name, [XML layer names, lowercase]), ...] in channel order.
    path: a CSV with a header row and a 'Marker' column (the channel name), optionally a 'Layers'
    column with the XML layer names that count for it, separated by ';' (default: the Marker itself).
    No path: one channel per layer in the XML, in the XML's order."""
    if not path:
        return [(n, [n.lower()]) for n in layer_names]
    out = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("Marker") or "").strip()
            if not name:
                continue
            alts = [a.strip().lower() for a in (row.get("Layers") or "").split(";") if a.strip()]
            out.append((name, alts or [name.lower()]))
    if not out:
        sys.exit(f"No classes read from {path} (needs a 'Marker' column)")
    return out


Image.MAX_IMAGE_PIXELS = None


def _xml_shape(e):
    def pts(node):
        if node is None:
            return np.zeros((0, 2), np.float32)
        return np.array([[float(c.text) for c in p.findall("coordinate")][:2] for p in node.findall("point")],
                        np.float32).reshape(-1, 2)
    holes = e.find("holes")
    return {"type": e.findtext("type") or "polyline", "points": pts(e.find("points")),
            "closed": (e.findtext("closed") or "true").strip().lower() == "true",
            "holes": [pts(h) for h in holes] if holes is not None else []}


def _json_shape(e):
    arr = lambda ps: np.array([p[:2] for p in ps], np.float32).reshape(-1, 2)
    return {"type": e.get("type", "polyline"), "points": arr(e.get("points", [])),
            "closed": bool(e.get("closed", True)),
            "holes": [arr(h) for h in e.get("holes", []) or []]}


def read_layers(path):
    """Annotation layers from a DSA/HistomicsUI .xml or .json file.
    Return ({layer name (lowercase): [shape, ...]}, [layer names as written, in order])."""
    found = []                                   # (layer name, [shape, ...]) in file order
    if path.lower().endswith(".json"):
        with open(path) as f:
            data = json.load(f)
        for ann in data if isinstance(data, list) else [data]:
            ann = ann.get("annotation", ann)     # accepts both {"name", "elements"} and Girder's {"annotation": {...}}
            found.append(((ann.get("name") or "").strip(), [_json_shape(e) for e in ann.get("elements", [])]))
            ann.clear()                          # free the raw JSON as we go
        del data
    else:
        for ann in ET.parse(path).getroot().findall("annotation"):
            els = ann.find("elements")
            found.append(((ann.findtext("name") or "").strip(),
                          [_xml_shape(e) for e in els] if els is not None else []))
    layers, order = {}, []
    for name, shapes in found:
        if name.lower() not in layers:
            order.append(name)
        layers.setdefault(name.lower(), []).extend(shapes)
    return layers, order


def draw_layer(shapes, size, scale):
    img = Image.new("L", size, 0)
    d = ImageDraw.Draw(img)
    skipped = 0
    sc = lambda ps: (np.asarray(ps, np.float64) / scale).ravel().tolist()
    for e in shapes:
        if e["type"] != "polyline":
            skipped += 1
            continue
        n = len(e["points"])
        pts = sc(e["points"])
        if n >= 3 and e["closed"]:
            d.polygon(pts, fill=255, outline=255)
            for h in e["holes"]:
                if len(h) >= 3:
                    d.polygon(sc(h), fill=0)
        elif n >= 2:
            d.line(pts, fill=255, width=1)
        elif n == 1:
            d.point(pts, fill=255)
    return np.asarray(img), skipped


def prep(svs, xml, out, factor, classes_csv=None, separate=False):
    import tifffile, tiffslide
    os.makedirs(out, exist_ok=True)
    name = os.path.splitext(os.path.basename(svs))[0]

    slide = tiffslide.TiffSlide(svs)
    W, H = slide.dimensions
    w, h = math.ceil(W / factor), math.ceil(H / factor)
    mpp = slide.properties.get("tiffslide.mpp-x")
    print(f"Slide {name}: full {W} x {H}, output {w} x {h} ({factor}x smaller), mpp {mpp}")

    meta_px = {}
    if mpp:
        meta_px = {"PhysicalSizeX": float(mpp) * W / w, "PhysicalSizeXUnit": "µm",
                   "PhysicalSizeY": float(mpp) * H / h, "PhysicalSizeYUnit": "µm"}

    # Annotations first (small), then one preallocated output image that everything is drawn into
    layers, order = read_layers(xml)
    CLASSES = load_classes(classes_csv, order)
    names = [c for c, _ in CLASSES]
    n_rgb = 0 if separate else 3
    img = np.zeros((n_rgb + len(CLASSES), h, w), np.uint8)
    print(f"Output image {img.shape} = {img.nbytes / 1e9:.2f} GB in memory")

    # Slide picture: read the closest pyramid level in strips and resize each strip exactly
    lvl = slide.get_best_level_for_downsample(factor)
    lw, lh = slide.level_dimensions[lvl]
    lds = W / lw                                  # level downsample
    fy = lh / h
    rgb_sep = np.zeros((h, w, 3), np.uint8) if separate else None
    STRIP = 512
    for y0 in range(0, h, STRIP):
        y1 = min(h, y0 + STRIP)
        r0 = max(0, int(math.floor(y0 * fy)) - 2)
        r1 = min(lh, int(math.ceil(y1 * fy)) + 2)
        part = slide.read_region((0, int(round(r0 * lds))), lvl, (lw, r1 - r0), as_array=True)[..., :3]
        part = Image.fromarray(np.ascontiguousarray(part))
        part = np.asarray(part.resize((w, y1 - y0), Image.LANCZOS, box=(0, y0 * fy - r0, lw, y1 * fy - r0)))
        if separate:
            rgb_sep[y0:y1] = part
        else:
            img[0:3, y0:y1] = part.transpose(2, 0, 1)
    if separate:
        rgb_path = os.path.join(out, f"{name}_rgb.ome.tif")
        tifffile.imwrite(rgb_path, rgb_sep, photometric="rgb", tile=(512, 512),
                         compression="zlib", ome=True, metadata={"axes": "YXS", **meta_px})
        print(f"Wrote {rgb_path}  shape {rgb_sep.shape}")
        del rgb_sep

    # Masks: one channel per class
    known = {n for _, ns in CLASSES for n in ns}
    report = []
    for k, (label, ns) in enumerate(CLASSES):
        els = [e for n in ns for e in layers.get(n, [])]
        found = any(n in layers for n in ns)
        mask, skipped = draw_layer(els, (w, h), factor)
        img[n_rgb + k] = mask
        pct = 100.0 * np.count_nonzero(mask) / mask.size
        del mask
        note = "" if found else "  <-- layer NOT in annotations, channel left empty"
        if skipped:
            note += f"  ({skipped} non-polyline shapes skipped)"
        report.append(f"  {label:<20} shapes {len(els):>6}  pixels on {pct:6.2f}%{note}")
    for n in layers:
        if n not in known:
            report.append(f"  extra layer in annotations not used: {n!r}")
    del layers

    if not separate:
        names = ["Red", "Green", "Blue"] + names
    img_path = os.path.join(out, f"{name}_{'masks' if separate else 'combined'}.ome.tif")
    tifffile.imwrite(img_path, img, tile=(512, 512), compression="zlib",
                     photometric="minisblack", ome=True,
                     metadata={"axes": "CYX", **meta_px, "Channel": {"Name": names}})
    print(f"Wrote {img_path}  shape {img.shape}")
    print("\n".join(report))
    del img

    csv_path = os.path.join(out, f"{name}_channels.csv")
    with open(csv_path, "w", newline="") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["Channel", "Marker"])
        for i, c in enumerate(names, 1):
            wr.writerow([i, c])
    print(f"Wrote {csv_path}")


def check(path):
    import tifffile
    with tifffile.TiffFile(path) as t:
        s = t.series[0]
        names = []
        if t.ome_metadata:
            root = ET.fromstring(t.ome_metadata)
            img = root.find(".//{*}Image")
            if img is not None:
                names = [c.get("Name") for c in img.findall(".//{*}Channel")]
        print(f"{os.path.basename(path)}: shape {s.shape} axes {s.axes} dtype {s.dtype} "
              f"levels {len(s.levels)} | channels {len(names)} | names {names}")
        if s.dtype == np.uint8 and "C" in s.axes:
            lvl = s.levels[-1].asarray()
            print(f"  smallest level values: {sorted(np.unique(lvl).tolist())[:10]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--svs"); ap.add_argument("--out")
    ap.add_argument("--xml", "--annotations", dest="xml", help="annotation file, .xml or .json")
    ap.add_argument("--factor", type=int, default=4)
    ap.add_argument("--classes", help="CSV with the channel order (see README); default: every layer in the XML")
    ap.add_argument("--separate", action="store_true",
                    help="write the slide and the masks as two images instead of one combined image")
    ap.add_argument("--check", nargs="+")
    a = ap.parse_args()
    if a.check:
        for p in a.check:
            check(p)
    elif a.svs and a.xml and a.out:
        prep(a.svs, a.xml, a.out, a.factor, a.classes, a.separate)
    else:
        ap.print_help(); sys.exit(1)
