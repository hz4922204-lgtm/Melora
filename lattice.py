# -*- coding: utf-8 -*-
"""Low-poly 3D lattice model (torus wireframe with per-face normals)."""
import math

import numpy as np


class LatticeRenderer:
    def __init__(self, radial_segments=22, tube_segments=12):
        self.r = radial_segments
        self.t = tube_segments
        self._build()
        self._t = 0.0

    def _build(self):
        r, t = self.r, self.t
        # Parametric torus vertices
        verts = []
        for i in range(r):
            u = 2 * math.pi * i / r
            for j in range(t):
                v = 2 * math.pi * j / t
                x = (1.0 + 0.42 * math.cos(v)) * math.cos(u)
                y = (1.0 + 0.42 * math.cos(v)) * math.sin(u)
                z = 0.42 * math.sin(v)
                verts.append((x, y, z))
        self.base = np.array(verts, dtype=np.float32)

        faces = []
        for i in range(r):
            for j in range(t):
                a = i * t + j
                b = i * t + (j + 1) % t
                c = ((i + 1) % r) * t + j
                d = ((i + 1) % r) * t + (j + 1) % t
                faces.append((a, b, d))
                faces.append((a, d, c))
        self.faces = np.array(faces, dtype=np.int32)

        # Edge set for wireframe (undirected)
        edges = set()
        for a, b, d in faces:
            for e in ((a, b), (b, d), (a, d)):
                edges.add((min(e), max(e)))
        self.edges = np.array(sorted(edges), dtype=np.int32)

        # Per-vertex band mapping: angle around the ring -> spectrum band
        ang = np.arctan2(self.base[:, 1], self.base[:, 0])  # -pi..pi
        band = ((ang + math.pi) / (2 * math.pi) * 47).astype(np.int32)
        self.vertex_band = np.clip(band, 0, 47)

        # Static per-vertex jitter phase for subtle organic motion
        rng = np.random.default_rng(7)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.base)).astype(np.float32)

    def update(self, dt, spectrum, level):
        """Advance animation state."""
        self._t += dt

    def geometry(self, spectrum, level):
        """Return (vertices Nx3, faces Mx3, vertex_colors Nx3 in 0..1)."""
        # Radial displacement per vertex from its spectrum band
        amp = spectrum[self.vertex_band]           # 0..1
        # idle breathing so it never looks frozen
        breathe = 0.02 * math.sin(self._t * 1.4) + 0.012 * math.sin(self._t * 2.7 + 1.0)
        wobble = 0.018 * np.sin(self._t * 2.2 + self.phase) * (0.35 + level)

        radial = 1.0 + breathe + 0.22 * amp + wobble
        verts = self.base * radial[:, None]
        # extra z ripple driven by music
        verts[:, 2] += 0.10 * amp * np.sin(self._t * 1.8 + self.phase)

        # Color: crystal blue base -> warm accent with energy
        base_col = np.array([0.22, 0.55, 1.00], dtype=np.float32)
        hot_col = np.array([1.00, 0.80, 0.25], dtype=np.float32)
        mix = np.clip(amp * 1.25, 0.0, 1.0)[:, None]
        colors = base_col[None, :] * (1 - mix) + hot_col[None, :] * mix
        colors *= (0.45 + 0.65 * level)          # overall dim when quiet
        return verts.astype(np.float32), self.faces, np.clip(colors, 0, 1)

    def project(self, verts, width, height, fov=3.2, dist=3.4):
        """Simple perspective projection -> screen coords + depth."""
        t = self._t * 0.35
        cy, sy = math.cos(t), math.sin(t)
        cx, sx = math.cos(0.42), math.sin(0.42)
        # rotate around Y then X
        x = verts[:, 0] * cy + verts[:, 2] * sy
        z = -verts[:, 0] * sy + verts[:, 2] * cy
        y = verts[:, 1] * cx - z * sx
        z2 = verts[:, 1] * sx + z * cx
        z2 += dist
        f = fov * min(width, height) / (2.2 * z2)
        sx_ = width / 2 + x * f
        sy_ = height / 2 - y * f
        return np.stack([sx_, sy_], axis=1), z2
