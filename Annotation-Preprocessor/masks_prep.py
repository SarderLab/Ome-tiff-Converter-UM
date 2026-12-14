#!/usr/bin/env python3
"""
Pre-processor for the OME-TIFF converter (does NOT change the converter).

From one slide (.svs) and its annotation file (.xml, DSA/HistomicsUI format) it writes,
both 4x smaller than the full slide and exactly the same size:
  <name>_masks.ome.tif   one channel per class, values 0 / 255 (uint8)
  <name>_rgb.ome.tif     the slide image (RGB)
  <name>_channels.csv    "Channel,Marker" list in the same order as the masks

These are then run through the converter as they are.
Usage:
  python masks_prep.py --svs slide.svs --xml slide.xml --out folder [--classes classes.csv] [--factor 4]
  python masks_prep.py --check file.ome.tiff      (prints shape + channel names)
"""
import argparse, csv, math, os, sys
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


def read_layers(xml_path):
    """Return ({layer name (lowercase): [element, ...]}, [layer names as written, in order])."""
    root = ET.parse(xml_path).getroot()
    layers, order = {}, []
    for ann in root.findall("annotation"):
        name = (ann.findtext("name") or "").strip()
        if name.lower() not in layers:
            order.append(name)
        els = ann.find("elements")
        layers.setdefault(name.lower(), []).extend(list(els) if els is not None else [])
    return layers, order


def points_of(node, scale):
    pts = []
    for p in node.findall("point"):
        c = [float(x.text) for x in p.findall("coordinate")]
        pts.append((c[0] / scale, c[1] / scale))
    return pts


def draw_layer(elements, size, scale):
    img = Image.new("L", size, 0)
    d = ImageDraw.Draw(img)
    skipped = 0
    for e in elements:
        if (e.findtext("type") or "polyline") != "polyline":
            skipped += 1
            continue
        pts = points_of(e.find("points"), scale)
        closed = (e.findtext("closed") or "true").strip().lower() == "true"
        if len(pts) >= 3 and closed:
            d.polygon(pts, fill=255, outline=255)
            holes = e.find("holes")
            if holes is not None:
                for h in holes:
                    hp = points_of(h, scale)
                    if len(hp) >= 3:
                        d.polygon(hp, fill=0)
        elif len(pts) >= 2:
            d.line(pts, fill=255, width=1)
        elif len(pts) == 1:
            d.point(pts, fill=255)
    return np.asarray(img), skipped


def prep(svs, xml, out, factor, classes_csv=None):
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

    # RGB: read the closest pyramid level, then resize to exactly w x h
    lvl = slide.get_best_level_for_downsample(factor)
    lw, lh = slide.level_dimensions[lvl]
    rgb = slide.read_region((0, 0), lvl, (lw, lh), as_array=True)[..., :3]
    if (lw, lh) != (w, h):
        rgb = np.asarray(Image.fromarray(rgb).resize((w, h), Image.LANCZOS))
    rgb_path = os.path.join(out, f"{name}_rgb.ome.tif")
    tifffile.imwrite(rgb_path, rgb, photometric="rgb", tile=(512, 512),
                     compression="zlib", ome=True, metadata={"axes": "YXS", **meta_px})
    print(f"Wrote {rgb_path}  shape {rgb.shape}")

    # Masks: one channel per class, same size as the RGB
    layers, order = read_layers(xml)
    CLASSES = load_classes(classes_csv, order)
    known = {n for _, names in CLASSES for n in names}
    stack, report = [], []
    for label, names in CLASSES:
        els = [e for n in names for e in layers.get(n, [])]
        found = any(n in layers for n in names)
        mask, skipped = draw_layer(els, (w, h), factor)
        stack.append(mask)
        pct = 100.0 * (mask > 0).mean()
        note = "" if found else "  <-- layer NOT in XML, channel left empty"
        if skipped:
            note += f"  ({skipped} non-polyline shapes skipped)"
        report.append(f"  {label:<20} shapes {len(els):>5}  pixels on {pct:6.2f}%{note}")
    for n in layers:
        if n not in known:
            report.append(f"  extra layer in XML not used: {n!r}")
    masks = np.stack(stack)
    mask_path = os.path.join(out, f"{name}_masks.ome.tif")
    tifffile.imwrite(mask_path, masks, tile=(512, 512), compression="zlib",
                     photometric="minisblack", ome=True,
                     metadata={"axes": "CYX", **meta_px,
                               "Channel": {"Name": [c for c, _ in CLASSES]}})
    print(f"Wrote {mask_path}  shape {masks.shape}")
    print("\n".join(report))

    csv_path = os.path.join(out, f"{name}_channels.csv")
    with open(csv_path, "w", newline="") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["Channel", "Marker"])
        for i, (c, _) in enumerate(CLASSES, 1):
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
    ap.add_argument("--svs"); ap.add_argument("--xml"); ap.add_argument("--out")
    ap.add_argument("--factor", type=int, default=4)
    ap.add_argument("--classes", help="CSV with the channel order (see README); default: every layer in the XML")
    ap.add_argument("--check", nargs="+")
    a = ap.parse_args()
    if a.check:
        for p in a.check:
            check(p)
    elif a.svs and a.xml and a.out:
        prep(a.svs, a.xml, a.out, a.factor, a.classes)
    else:
        ap.print_help(); sys.exit(1)
