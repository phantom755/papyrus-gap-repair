"""Local ZYX volumes, bounded reads and conservative metadata handling."""

import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile

# This is a crop-scale algorithm. Component labels and Euler scratch arrays
# can require many times the input memory, particularly for dense crops.
MAX_VOXELS = 512**3


@dataclass
class Volume:
    data: np.ndarray
    origin: tuple[int, int, int]
    full_shape: tuple[int, int, int]
    spacing: tuple[float, float, float] | None = None
    translation: tuple[float, float, float] | None = None
    units: tuple[str, str, str] | None = None

    def grid(self):
        return {
            "axes": "ZYX",
            "origin_zyx": list(self.origin),
            "source_shape_zyx": list(self.full_shape),
            "shape_zyx": list(self.data.shape),
            "spacing_zyx": self.spacing,
            "translation_zyx": self.translation,
            "units_zyx": self.units,
        }


def _bounds(shape, roi):
    if len(shape) != 3 or min(shape) < 1:
        raise ValueError("Use one nonempty 3-D ZYX volume without channels or time.")
    if roi is None:
        roi = (0, 0, 0, *shape)
    if len(roi) != 6 or any(type(t) is not int for t in roi):
        raise ValueError("ROI needs six integer indices z0 y0 x0 z1 y1 x1.")
    slices = []
    for start, stop, n in zip(roi[:3], roi[3:], shape, strict=True):
        if not 0 <= start < stop <= n:
            raise ValueError(
                "ROI must lie within the data. Stop indices are exclusive."
            )
        slices.append(slice(start, stop))
    if math.prod(x.stop - x.start for x in slices) > MAX_VOXELS:
        raise ValueError("Choose a smaller ROI of at most 512 cubed voxels.")
    return tuple(slices)


def _numeric(a):
    if a.dtype.kind not in "buif" or a.dtype.itemsize > 8:
        raise ValueError("Use scalar numeric data up to 64 bits.")


def _spatial(v, name):
    if v is None:
        return None
    vals = np.asarray(v, dtype=float)
    if vals.shape != (3,) or not np.isfinite(vals).all():
        raise ValueError("Invalid spatial metadata for " + name)
    return tuple(float(i) for i in vals)


def _zarr():
    try:
        import zarr
    except ImportError as exc:
        raise ValueError("Install the zarr extra for local Zarr v2 support.") from exc
    if not zarr.__version__.startswith("2."):
        raise ValueError("Use the zarr extra in a separate environment with Zarr 2.")
    return zarr


def _zarr_grid(root, a, key):
    attrs = a.attrs.asdict()
    axes = attrs.get("_ARRAY_DIMENSIONS", attrs.get("axes", "zyx"))
    spacing = attrs.get("spacing_zyx")
    translation = attrs.get("translation_zyx")
    units = attrs.get("units_zyx")
    if key and "multiscales" in root.attrs:
        matches = [
            (ms, ds)
            for ms in root.attrs["multiscales"]
            for ds in ms.get("datasets", [])
            if ds.get("path") == key
        ]
        if len(matches) != 1:
            raise ValueError("Choose a unique listed OME-Zarr level.")
        ms, ds = matches[0]
        axes = ms.get("axes", axes)
        if ms.get("coordinateTransformations"):
            raise ValueError("Global OME transforms need explicit alignment first.")
        seen = set()
        for transform in ds.get("coordinateTransformations", []):
            kind = transform.get("type")
            if (
                kind in seen
                or kind not in ("scale", "translation")
                or (kind == "scale" and "translation" in seen)
            ):
                raise ValueError("Only scale then translation are supported.")
            seen.add(kind)
            if kind == "scale":
                spacing = transform["scale"]
            else:
                translation = transform["translation"]
    names = [d.get("name", "") if isinstance(d, dict) else d for d in axes]
    if [str(n).lower() for n in names] != ["z", "y", "x"]:
        raise ValueError("Only ZYX spatial axes are supported.")
    if all(isinstance(d, dict) for d in axes):
        units = [d.get("unit", "") for d in axes]
    if units is not None:
        if (
            not isinstance(units, (tuple, list))
            or len(units) != 3
            or len(set(units)) != 1
        ):
            raise ValueError("Use identical physical units along all three axes.")
        units = tuple(units)
    spacing = _spatial(spacing, "spacing")
    translation = _spatial(translation, "translation")
    if spacing is not None and (
        min(spacing) <= 0 or max(spacing) > min(spacing) * 1.05
    ):
        raise ValueError("Resample anisotropic data to an isotropic grid first.")
    return spacing, translation, units


def _load_zarr(path, key, roi):
    zarr = _zarr()
    root = zarr.open(str(path), mode="r")
    if isinstance(root, zarr.Group):
        if not key:
            raise ValueError("A Zarr group needs a relative array key, for example 0.")
        if (
            any(p in ("", ".", "..") for p in key.split("/"))
            or "\\" in key
            or ":" in key
        ):
            raise ValueError("Invalid array key.")
        a = root[key]
        if not isinstance(a, zarr.Array):
            raise ValueError("Choose a Zarr array within this group.")
    else:
        if key:
            raise ValueError("Omit the array key for a standalone Zarr array.")
        a = root
    _numeric(a)
    s = _bounds(a.shape, roi)
    spacing, translation, units = _zarr_grid(root, a, key)
    # A missing chunk can mean a legal sparse fill, or a broken download.
    # Reject both rather than interpreting missing CT as evidence of air.
    folder = path / key if key else path
    metadata = json.loads((folder / ".zarray").read_text(encoding="utf-8"))
    sep = metadata.get("dimension_separator", ".")
    if sep not in (".", "/"):
        raise ValueError("Unsupported chunk separator")
    ranges = [
        range(sec.start // chunk, (sec.stop - 1) // chunk + 1)
        for sec, chunk in zip(s, a.chunks, strict=True)
    ]
    for chunk in itertools.product(*ranges):
        name = sep.join(map(str, chunk))
        if not (folder / name).is_file():
            raise ValueError(
                "Missing Zarr chunk " + name + ". Materialize sparse fill values first."
            )
    origin = tuple(i.start for i in s)
    if spacing is not None:
        translation = tuple(
            ((translation or (0.0,) * 3)[i] + origin[i] * spacing[i]) for i in range(3)
        )
    elif translation is not None and any(origin):
        raise ValueError("Cannot translate a cropped grid without scale metadata.")
    return Volume(a[s], origin, tuple(a.shape), spacing, translation, units)


def read_volume(path, *, key=None, roi=None):
    """Read a scalar TIFF stack or a local Zarr v2 array (optionally in OME-Zarr)."""
    path = Path(path)
    if path.is_dir():
        return _load_zarr(path, key, roi)
    if key:
        raise ValueError("Array keys only apply to Zarr groups.")
    if path.suffix.lower() not in (".tif", ".tiff"):
        raise ValueError("Use a .tif/.tiff stack or local Zarr v2 directory.")
    with tifffile.TiffFile(path) as f:
        if len(f.series) != 1:
            raise ValueError("Use a TIFF with exactly one image series.")
        a = f.series[0]
        _numeric(a)
        s = _bounds(a.shape, roi)
        if a.axes not in ("ZYX", "QYX", "IYX"):
            raise ValueError("Use a scalar TIFF stack in ZYX order.")
        if math.prod(a.shape) > MAX_VOXELS:
            raise ValueError("Convert large TIFFs to Zarr before selecting a region.")
        data = np.ascontiguousarray(a.asarray(maxworkers=2)[s])
    return Volume(data, tuple(x.start for x in s), tuple(a.shape))


def check_pair(scan, labels):
    if (
        scan.data.shape != labels.data.shape
        or scan.origin != labels.origin
        or scan.full_shape != labels.full_shape
    ):
        raise ValueError("Volume shapes or selected regions do not match.")
    for prop in ("spacing", "translation", "units"):
        a, b = getattr(scan, prop), getattr(labels, prop)
        if a is None or b is None:
            continue
        if a != b if prop == "units" else not np.allclose(a, b, rtol=1e-7, atol=1e-7):
            raise ValueError("Incompatible spatial metadata for " + prop)


def write_volume(path, data, grid):
    """Write a new standalone label crop. Never modify the source store."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(str(path))
    if path.suffix.lower() == ".zarr":
        zarr = _zarr()
        a = zarr.open_array(
            str(path),
            mode="w-",
            shape=data.shape,
            chunks=tuple(min(n, 64) for n in data.shape),
            dtype=data.dtype,
            write_empty_chunks=True,
        )
        a[:] = data
        a.attrs.update({k: v for k, v in grid.items() if v is not None})
        a.attrs["_ARRAY_DIMENSIONS"] = ["z", "y", "x"]
    elif path.suffix.lower() in (".tif", ".tiff"):
        tifffile.imwrite(
            path,
            data,
            metadata={"axes": "ZYX"},
            photometric="minisblack",
            compression="zlib",
        )
    else:
        raise ValueError("Use .tif or .zarr output.")
