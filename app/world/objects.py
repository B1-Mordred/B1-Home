"""Opt-in visual matching of close-ups. Persist only an edge descriptor and colour histogram."""

import base64
import math

import numpy as np

from .. import vision


def describe(signature):
    rgb = (
        np.frombuffer(base64.b64decode(signature, validate=True), dtype=np.uint8)
        .reshape(16, 16, 3)
        .astype(float)
    )
    gray = rgb.mean(axis=2)
    if gray.std() < 9:
        raise ValueError("Mehr Kontrast oder engeren Ausschnitt wählen")
    # Compare directional edges across 4 x 4 cells. Keep no JPEG or recoverable colour thumbnail.
    gy, gx = np.gradient(gray)
    orientations = np.rint(np.arctan2(gy, gx) * 4 / np.pi).astype(int) % 8
    weight = np.hypot(gx, gy)
    cells = []
    for y in range(0, 16, 4):
        for x in range(0, 16, 4):
            region = np.s_[y : y + 4, x : x + 4]
            cells.extend(
                np.bincount(orientations[region].ravel(), weights=weight[region].ravel(), minlength=8)
            )

    def unit(v):
        arr = np.sqrt(v)
        norm = np.linalg.norm(arr)
        if norm < 1e-6:
            raise ValueError()
        return np.round(arr / norm, 5).tolist()

    color = np.floor(rgb / 64).astype(int)
    hist = np.bincount((color[:, :, 0] * 16 + color[:, :, 1] * 4 + color[:, :, 2]).ravel(), minlength=64)
    return dict(shape=unit(cells), color=unit(hist))


def compare(first, second):
    score = sum(
        w * float(np.dot(first[name], second[name])) for name, w in (("shape", 0.75), ("color", 0.25))
    )
    if not math.isfinite(score):
        raise ValueError()
    return max(0, min(100, round(score * 100)))


def changes(first, second):
    a, b = (np.asarray(x["shape"]).reshape(4, 4, 8) for x in (first, second))
    # Report the location of the largest edge changes, not a component identity.
    squares = np.square(a - b).sum(axis=2)
    if squares.sum() < 0.015:
        return []
    regions = []
    for y, vertical in enumerate(("oben", "unten")):
        for x, horizontal in enumerate(("links", "rechts")):
            amount = squares[2 * y : 2 * y + 2, 2 * x : 2 * x + 2].sum()
            if amount >= 0.30 * squares.sum():
                regions.append(vertical + " " + horizontal)
    return regions


def match(descriptor, rows):
    best = {}
    for row in rows:
        key = row["subject"].casefold()
        score = compare(descriptor, row["descriptor"])
        if key not in best or best[key]["score"] < score:
            best[key] = dict(subject=row["subject"], score=score, reference=row["id"])
    hits = sorted(best.values(), key=lambda x: -x["score"])
    certain = bool(
        hits and hits[0]["score"] >= 86 and (len(hits) == 1 or hits[0]["score"] - hits[1]["score"] >= 7)
    )
    return dict(hits=hits[:3], candidate=hits[0]["subject"] if certain else "", unclear=not certain)


async def inspect(image, refs):
    if not vision.enabled():
        raise ValueError()
    frame = await vision.sanitize(dict(image=image))
    if frame["risk"] or frame["masked"]:
        raise ValueError()
    descriptor = describe(frame["signature"])
    return descriptor, match(descriptor, refs)
