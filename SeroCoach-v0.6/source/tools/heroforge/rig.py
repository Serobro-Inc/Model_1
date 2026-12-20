"""Skeleton template (bone names, hierarchy, rest orientations from an existing Mixamo-compatible avatar), per-hero
proportions (bone lengths scaled, orientations kept so every TalkingHead pose / Mixamo clip still fits), and a glTF
binary writer for skinned meshes with morph targets."""
import json, struct
import numpy as np


def _load_json(path):
    d = open(path, 'rb').read(); n = struct.unpack('<I', d[12:16])[0]
    return json.loads(d[20:20 + n])


def _trs(t, r, s):
    x, y, z, w = r
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4); M[:3, :3] = R * np.asarray(s); M[:3, 3] = t
    return M


class Skeleton:
    """Bones of the template avatar (joints of its skin), local TRS, parent links."""
    def __init__(self, glb):
        j = _load_json(glb); N = j['nodes']; par = {}
        for i, nd in enumerate(N):
            for c in nd.get('children', []):
                par[c] = i
        joints = j['skins'][0]['joints']; jset = set(joints)
        self.names = [N[i]['name'] for i in joints]
        self.parent = {}; self.T = {}; self.R = {}; self.S = {}
        for i in joints:
            nd = N[i]; nm = nd['name']
            self.T[nm] = np.array(nd.get('translation', [0, 0, 0]), float)
            self.R[nm] = np.array(nd.get('rotation', [0, 0, 0, 1]), float)
            self.S[nm] = np.array(nd.get('scale', [1, 1, 1]), float)
            p = par.get(i); self.parent[nm] = N[p]['name'] if p in jset else None
        self.children = {n: [c for c in self.names if self.parent[c] == n] for n in self.names}

    def scaled(self, factor):
        """New skeleton: each bone's translation (its offset from the parent joint) times factor(name, T)."""
        s = Skeleton.__new__(Skeleton)
        s.names = list(self.names); s.parent = dict(self.parent); s.children = dict(self.children)
        s.R = {k: v.copy() for k, v in self.R.items()}; s.S = {k: np.ones(3) for k in self.names}
        s.T = {n: self.T[n] * np.asarray(factor(n, self.T[n]), float) for n in self.names}
        return s

    def globals(self):
        G = {}
        for n in self.names:   # template order is parent-first
            M = _trs(self.T[n], self.R[n], self.S[n]); p = self.parent[n]
            G[n] = (G[p] @ M) if p else M
        return G

    def joints(self):
        return {n: M[:3, 3].astype(np.float32) for n, M in self.globals().items()}


# ------------------------------------------------------------------ glTF writer
class GLB:
    def __init__(self):
        self.bin = bytearray(); self.views = []; self.acc = []; self.meshes = []; self.mats = []; self.mat_ix = {}
        self.images = []; self.textures = []

    def _view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': len(data)}
        if target:
            v['target'] = target
        self.bin += data; self.views.append(v); return len(self.views) - 1

    def accessor(self, arr, kind, ctype, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = {'bufferView': self._view(arr.tobytes(), target), 'componentType': ctype, 'count': int(arr.shape[0]), 'type': kind}
        if minmax:
            a['min'] = arr.min(axis=0).astype(float).tolist(); a['max'] = arr.max(axis=0).astype(float).tolist()
        self.acc.append(a); return len(self.acc) - 1

    def sparse_vec3(self, d):
        """Morph target deltas as a sparse accessor (most vertices of a face shape do not move)."""
        d = np.ascontiguousarray(d, np.float32); nz = np.nonzero(np.abs(d).max(axis=1) > 1e-7)[0].astype(np.uint32)
        a = {'componentType': 5126, 'count': int(d.shape[0]), 'type': 'VEC3', 'min': d.min(axis=0).astype(float).tolist(), 'max': d.max(axis=0).astype(float).tolist()}
        if len(nz):
            a['sparse'] = {'count': int(len(nz)), 'indices': {'bufferView': self._view(nz.tobytes()), 'componentType': 5125},
                           'values': {'bufferView': self._view(np.ascontiguousarray(d[nz]).tobytes())}}
        self.acc.append(a); return len(self.acc) - 1

    def texture_png(self, png_bytes):
        iv = self._view(png_bytes); self.images.append({'bufferView': iv, 'mimeType': 'image/png'})
        self.textures.append({'source': len(self.images) - 1, 'sampler': 0}); return len(self.textures) - 1

    def material(self, name, color, metal=0.0, rough=0.6, emissive=(0, 0, 0), tex=None, double=False, vcol=False):
        if name in self.mat_ix:
            return self.mat_ix[name]
        m = {'name': name, 'pbrMetallicRoughness': {'baseColorFactor': list(color) + [1.0] if len(color) == 3 else list(color),
                                                    'metallicFactor': metal, 'roughnessFactor': rough}, 'emissiveFactor': list(emissive)}
        if tex is not None:
            m['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex}
        if double:
            m['doubleSided'] = True
        self.mats.append(m); self.mat_ix[name] = len(self.mats) - 1; return self.mat_ix[name]

    def mesh(self, name, prims, target_names=None):
        """prims: list of dicts {pos, nrm, idx, joints, weights, material, color?, uv?, targets?: [dpos...]}"""
        out = []
        for p in prims:
            at = {'POSITION': self.accessor(p['pos'].astype(np.float32), 'VEC3', 5126, 34962, True),
                  'NORMAL': self.accessor(p['nrm'].astype(np.float32), 'VEC3', 5126, 34962),
                  'JOINTS_0': self.accessor(p['joints'].astype(np.uint16), 'VEC4', 5123, 34962),
                  'WEIGHTS_0': self.accessor(p['weights'].astype(np.float32), 'VEC4', 5126, 34962)}
            if p.get('uv') is not None:
                at['TEXCOORD_0'] = self.accessor(p['uv'].astype(np.float32), 'VEC2', 5126, 34962)
            if p.get('color') is not None:
                at['COLOR_0'] = self.accessor(p['color'].astype(np.float32), 'VEC3', 5126, 34962)
            pr = {'attributes': at, 'indices': self.accessor(p['idx'].astype(np.uint32).reshape(-1, 1), 'SCALAR', 5125, 34963),
                  'material': p['material']}
            if p.get('targets') is not None:
                pr['targets'] = [{'POSITION': self.sparse_vec3(d)} for d in p['targets']]
            out.append(pr)
        m = {'name': name, 'primitives': out}
        if target_names:
            m['extras'] = {'targetNames': list(target_names)}; m['weights'] = [0.0] * len(target_names)
        self.meshes.append(m); return len(self.meshes) - 1

    def write(self, path, sk, mesh_names):
        G = sk.globals()
        nodes = [{'name': 'Armature', 'children': []}]
        ix = {}
        for n in sk.names:
            ix[n] = len(nodes)
            nodes.append({'name': n, 'translation': sk.T[n].tolist(), 'rotation': sk.R[n].tolist()})
        for n in sk.names:
            ch = [ix[c] for c in sk.children[n]]
            if ch:
                nodes[ix[n]]['children'] = ch
        roots = [ix[n] for n in sk.names if sk.parent[n] is None]
        nodes[0]['children'] += roots
        ibm = np.stack([np.linalg.inv(G[n]).T.reshape(-1) for n in sk.names]).astype(np.float32)   # column-major
        skin = {'joints': [ix[n] for n in sk.names], 'inverseBindMatrices': self.accessor(ibm, 'MAT4', 5126)}
        for mi, nm in enumerate(mesh_names):
            nodes.append({'name': nm, 'mesh': mi, 'skin': 0}); nodes[0]['children'].append(len(nodes) - 1)
        j = {'asset': {'version': '2.0', 'generator': 'Sero heroforge'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': nodes,
             'skins': [skin], 'meshes': self.meshes, 'materials': self.mats, 'accessors': self.acc, 'bufferViews': self.views,
             'buffers': [{'byteLength': len(self.bin)}]}
        if self.images:
            j['images'] = self.images; j['textures'] = self.textures; j['samplers'] = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 33071}]
        js = json.dumps(j, separators=(',', ':')).encode()
        js += b' ' * ((4 - len(js) % 4) % 4)
        while len(self.bin) % 4:
            self.bin.append(0)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, total))
            f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
            f.write(struct.pack('<II', len(self.bin), 0x004E4942)); f.write(bytes(self.bin))
