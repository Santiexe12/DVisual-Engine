# SPDX-License-Identifier: GPL-3.0-or-later
"""Piecewise affine face filter. All triangle IDs belong to the still reference."""
import numpy as np
from .gestures import ANCHORS
from .paint import span

# Additional tracked samples for new references. Fixed order for stored geometry.
SAMPLES = (109, 67, 103, 54, 21, 162, 127, 93, 132, 58, 136, 150, 176,
           338, 297, 332, 284, 251, 389, 356, 323, 361, 288, 365, 379, 400,
           151, 9, 108, 69, 104, 337, 299, 333, 50, 280, 205, 425, 101, 330,
           117, 346, 207, 427, 199, 18, 83, 313, 98, 327, 195, 5)


def samples(face):
    return face[list(SAMPLES), :2].astype(float)


def _triangles(xy):
    import cv2
    # Translate virtual vertices into the positive subdivision rectangle.
    local = (xy - xy.min(0) + 5).astype(np.float32)
    w, h = np.ceil(local.max(0) + 5).astype(int)
    subdiv = cv2.Subdiv2D((0, 0, int(w), int(h)))
    for p in local:
        subdiv.insert(tuple(map(float, p)))
    tris = np.asarray(subdiv.getTriangleList()).reshape(-1, 3, 2)
    if not len(tris):
        raise ValueError("alignment")
    idx = np.argmin(((tris[:, :, None] - local)**2).sum(-1), axis=-1)
    ref = xy[idx]
    edges = ref[:, 1:] - ref[:, :1]
    det = np.linalg.det(edges)
    # Reject slivers. Their inverse magnifies noise near profile contours.
    idx = idx[abs(det) > np.maximum(.1, .012 * (edges**2).sum(-1).max(1))]
    if len(idx) < 3:
        raise ValueError("alignment")
    return idx


def _weights(points, triangles, good):
    """Bind a batch once. Do not project onto a folded or hidden triangle."""
    base = triangles[:, 0]
    edges = triangles[:, 1:] - base[:, None]
    inv = np.zeros_like(edges)
    inv[good] = np.linalg.inv(edges[good])
    ids, weights = [], []
    for start in range(0, len(points), 256):
        delta = points[start:start+256, None] - base
        uv = np.einsum('nti,tij->ntj', delta, inv)
        bary = np.concatenate((1-uv.sum(-1, keepdims=True), uv), axis=2)
        score = bary.min(-1)
        score[:, ~good] = -np.inf
        best = score.argmax(1)
        row = np.arange(len(best))
        weights.append(bary[row, best])
        ids.append(np.where(score[row, best] >= -1e-5, best, -1))
    return np.concatenate(ids), np.concatenate(weights)


class Surface:
    """Bind once on the photograph. Smooth residual motion in face coordinates."""
    def __init__(self, view, points):
        source = view["automatic"] or points
        self.keys = [k for k, i in ANCHORS.items() if i is not None and k in source]
        self.size = span(source)
        if len(self.keys) < 6 or self.size < 30:
            raise ValueError("anchors")
        xy = [source[k] for k in self.keys]
        self.extra = "surface_xy" in view
        if self.extra:
            xy.extend(view["surface_xy"])
        self.count = len(xy)
        self.origin = np.asarray(source.get("root", np.mean(xy, axis=0)), float)
        # Estimate the missing upper scalp from the reference axes, not a
        # detector's per-frame estimate of the hairline.
        if "forehead" in source and "root" in source:
            top = np.asarray(source["forehead"])
            up = top - self.origin
            up = up / max(1., np.linalg.norm(up))
            right = np.array([-up[1], up[0]])
            xy.extend(top + self.size * (height*up + side*right)
                      for height in (-.13, .48) for side in (-.54, 0, .54)
                      if side or height > 0)
        self.source = np.asarray(xy, float)
        self.idx = _triangles(self.source)
        self.ref = self.source[self.idx]
        self.det = np.linalg.det(self.ref[:, 1:]-self.ref[:, :1])
        self.extended = (self.idx >= self.count).any(axis=1)
        self.pose = np.asarray(view["estimated_pose_deg"])
        self.time = None
        self.frame = None
        self.cache = {}
        self.valid = False

    def track(self, packet, live):
        if self.frame is packet:
            return self.valid
        self.frame = packet
        self.valid = False
        if packet.count != 1 or any(k not in live for k in self.keys):
            self.time = None
            return False
        yaw, pitch = np.subtract(packet.angles, self.pose)
        if abs(yaw) > 64 or abs(pitch) > 44:
            self.time = None
            return False
        xy = [live[k] for k in self.keys]
        if self.extra:
            xy.extend(samples(packet.face))
        dst = np.asarray(xy)
        scale = span(live)
        if scale < 30 or not np.isfinite(dst).all():
            return False
        src = self.source[:self.count]
        design = np.column_stack((src, np.ones(len(src))))
        # Finger and palm occlusion can shift the detected landmarks. Use the
        # unobstructed face to estimate head motion and keep local offsets
        # under the hand from the previous reliable frame.
        covered = np.zeros(len(src), bool)
        for hand in packet.hands:
            hand_xy = hand.xy * packet.rgb.shape[1::-1]
            dist = ((dst[:, None]-hand_xy)**2).sum(2)
            covered |= dist.min(1) < (.085*scale)**2
        good = ~covered
        if good.sum() < max(6, .45*len(src)):
            self.time = None
            return False
        for _ in range(2):
            mat = np.linalg.lstsq(design[good], dst[good], rcond=None)[0]
            good = (~covered) & (np.linalg.norm(dst-design@mat, axis=1) < .18*scale)
            if good.sum() < max(6, .45*len(src), .68*(~covered).sum()):
                return False
        linear = mat[:2]
        area = np.linalg.det(linear)
        if area <= 0 or np.linalg.cond(linear) > 4:
            return False
        self.inverse = np.linalg.inv(linear)
        self.scale = np.sqrt(area)
        offset = (dst-design@mat) @ self.inverse
        offset[~good] = 0
        dt = (packet.t_ns-self.time)*1e-9 if self.time is not None else 1.
        if 0 < dt < .30:
            offset[~good] = self.offset[~good]
            # Large motions respond quickly. Suppress subpixel shimmer at rest.
            movement = np.linalg.norm(offset-self.offset, axis=1)/self.size
            alpha = 1-np.exp(-dt*(7+np.minimum(60, movement*900)))
            offset = self.offset + alpha[:, None]*(offset-self.offset)
            jump = np.linalg.norm(self.source@linear+mat[2]-self.global_xy, axis=1).mean()/scale
            blend = min(1., .52 + 22*jump)
            candidate = blend*mat + (1-blend)*self.mat
            if np.linalg.det(candidate[:2]) > .5*area:
                mat = candidate
                linear = mat[:2]
                area = np.linalg.det(linear)
                self.scale = np.sqrt(area)
                self.inverse = np.linalg.inv(linear)
        self.mat, self.offset, self.time = mat, offset, packet.t_ns
        self.global_xy = self.source@linear+mat[2]
        self.target = self.global_xy.copy()
        self.target[:self.count] += offset@linear
        self.tris = self.target[self.idx]
        edges = self.tris[:, 1:]-self.tris[:, :1]
        ratio = np.linalg.det(edges)/(self.det*area)
        self.good = (ratio > .16) & (ratio < 4)
        # The far cheek can still be reported through the nose by the detector.
        self.yaw = yaw
        self.valid = bool(self.good.mean() > .45)
        return self.valid

    def visible(self, xy):
        x = (xy[:, 0]-self.origin[0])/self.size
        return np.sign(self.yaw)*x <= max(.06, .52 - max(0., abs(self.yaw)-27)*.013)

    def project(self, points, key=None):
        """Return pixels, visibility and a mask of extrapolated samples."""
        xy = np.asarray(points, float).reshape(-1, 2)
        if key is not None and key in self.cache:
            ids, weights = self.cache[key]
        else:
            ids, weights = _weights(xy, self.ref, np.ones(len(self.ref), bool))
            if key is not None:
                self.cache[key] = ids, weights
        outside = ids < 0
        out = np.einsum('ni,nij->nj', weights, self.tris[ids])
        out[outside] = xy[outside]@self.mat[:2]+self.mat[2]
        virtual_weight = (weights*(self.idx[ids] >= self.count)).sum(1)
        estimated = outside | (self.extended[ids] & (virtual_weight > .08))
        return out, (outside | self.good[ids]) & self.visible(xy), estimated

    def unproject(self, tip):
        xy = np.asarray(tip, float).reshape(1, 2)
        ids, weights = _weights(xy, self.tris, self.good)
        if ids[0] < 0:
            pt = (xy[0]-self.mat[2])@self.inverse
            # Reject gaps inside folded triangles, allow the outer reference margin.
            assigned, _ = _weights(pt[None], self.ref, np.ones(len(self.ref), bool))
            if assigned[0] >= 0:
                return None
        else:
            pt = weights[0]@self.ref[ids[0]]
        return pt if self.visible(pt[None])[0] else None
