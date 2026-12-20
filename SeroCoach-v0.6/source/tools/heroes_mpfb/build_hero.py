"""Runs inside Blender (python blender.py run build_hero.py <hero>): builds one hero from scratch with MPFB 2 + free MakeHuman
assets and exports deps/avatars/mh_<hero>.glb for the lifelike mentors.

Steps: body + face shape (MakeHuman macro / detail targets) -> baked into the mesh -> ARKit face units + Oculus visemes loaded
as live blend shapes (lip-sync, expressions) -> Mixamo rig (bone names without the 'mixamorig:' prefix, eye bones added) ->
eyes, brows, lashes, teeth, tongue, hair, suit, shoes -> face shapes carried to the brows / lashes / teeth / eyes -> realistic
skin (game-engine material: textures that survive glTF) -> helper geometry removed -> GLB."""
import json, os, sys
import bpy
import bmesh
from mathutils import Vector
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.assetservice import AssetService
from bl_ext.user_default.mpfb.services.faceservice import FaceService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OUT = os.path.join(PKG, 'deps', 'avatars')
sys.path.insert(0, HERE)
from hero_specs import HEROES  # noqa: E402


def log(*a):
    print('[hero]', *a, flush=True)


def asset(sub, name, kind='mhclo'):
    lst = AssetService.get_asset_list(sub, kind)
    for k, v in lst.items():
        if k.lower() == name.lower():
            return v.get('full_path') or v.get('fullPath') or v.get('path')
    raise KeyError('%s asset not found: %s (have %s)' % (sub, name, ', '.join(sorted(lst)[:40])))


def double_side(path):
    """MakeHuman eyes / teeth / tongue / clothes are partly wound inside-out (Blender shows both sides, so it never shows there):
    mark every material except the skin double-sided in the exported GLB."""
    import struct
    d = open(path, 'rb').read(); n = struct.unpack('<I', d[12:16])[0]; j = json.loads(d[20:20 + n]); rest = d[20 + n:]
    import re
    for m in j.get('materials', []):
        m['name'] = re.sub(r'\.\d{3}$', '', m.get('name') or '')   # Human.body.004 -> Human.body (several heroes per Blender session)
        nm = m['name'].lower()
        if m.get('name') != 'Human.body':
            m['doubleSided'] = True
        # MakeHuman materials export as alpha BLEND (transparent, depth-sorted per object: the skin then covered the eyes and
        # teeth). Solid parts opaque; hair / brows / lashes cut out with an alpha mask
        if any(k in nm for k in ('hair', 'braid', 'bob', 'long0', 'short0', 'ponytail', 'afro', 'eyebrow', 'eyelash', 'bun')):
            m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.45
        else:
            m['alphaMode'] = 'OPAQUE'; m.pop('alphaCutoff', None)
    js = json.dumps(j, separators=(',', ':')).encode(); js += b' ' * ((4 - len(js) % 4) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + len(rest))); f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js); f.write(rest)


def simple_materials():
    """MakeHuman node materials hold several images (diffuse, normal, bump, ao...); glTF then took the wrong one as the colour
    (grey hair and brows). Every part except the skin and the eyes gets a plain Principled material: colour + alpha from its
    diffuse image."""
    import re
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.name == 'Human' or 'high-poly' in o.name.lower():
            continue
        for slot in o.material_slots:
            m = slot.material
            if not m or not m.use_nodes:
                continue
            imgs = [n.image for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
            diff = next((i for i in imgs if re.search(r'diffuse|color|albedo|_d\.|basecolor', (i.filepath or i.name).lower())), None)
            if diff is None:
                diff = next((i for i in imgs if not re.search(r'normal|bump|_nm|_n\.|ao|spec|rough|metal|disp|height|trans', (i.filepath or i.name).lower())), None)
            if diff is None:
                log('material', m.name, 'no diffuse image among', [i.name for i in imgs]); continue
            nm = bpy.data.materials.new(m.name.split('.')[0] + '.' + m.name.split('.')[1] if m.name.count('.') else m.name); nm.use_nodes = True
            nt = nm.node_tree; bsdf = nt.nodes.get('Principled BSDF'); tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = diff
            nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color']); nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
            bsdf.inputs['Roughness'].default_value = 0.55
            slot.material = nm
            log('material', m.name, '<-', diff.name)


def drop_cornea():
    """MakeHuman high-poly eyes = eyeball + a transparent cornea shell in front of it; as an opaque glTF material the shell
    covered the iris (black eyes). Keep the bigger loose part of each eye (the eyeball)."""
    import bmesh as _bm
    for o in bpy.data.objects:
        if o.type != 'MESH' or 'high-poly' not in o.name.lower():
            continue
        b = _bm.new(); b.from_mesh(o.data); b.verts.ensure_lookup_table()
        seen, parts = set(), []
        for v in b.verts:
            if v.index in seen:
                continue
            stack, comp = [v], []
            seen.add(v.index)
            while stack:
                x = stack.pop(); comp.append(x)
                for e in x.link_edges:
                    y = e.other_vert(x)
                    if y.index not in seen:
                        seen.add(y.index); stack.append(y)
            parts.append(comp)
        keep = set()
        for side in (1, -1):
            mine = [p for p in parts if (sum(v.co.x for v in p) / len(p)) * side > 0]
            if mine:
                keep |= {v.index for v in max(mine, key=len)}
        kill = [v for v in b.verts if v.index not in keep]
        log('eyes', o.name, 'loose parts', len(parts), 'removed', len(kill), 'vertices (cornea shells)')
        _bm.ops.delete(b, geom=kill, context='VERTS'); b.to_mesh(o.data); b.free(); o.data.update()


RIGID_HEAD = ('high-poly', 'low-poly', 'teeth', 'tongue', 'eyebrow', 'eyelash')


def fix_weights(rig, body):
    """Every vertex must move with existing bones of the Mixamo rig. MakeHuman weights some parts to bones this rig does not have
    (eye, jaw, breast bones): eyes / teeth / tongue / brows / lashes go fully to the Head (their motion comes from the face
    blend shapes); any other vertex without a valid weight copies the weights of the nearest body vertex."""
    from mathutils.kdtree import KDTree
    bones = {b.name for b in rig.data.bones if b.use_deform}
    bgi = {g.index: g.name for g in body.vertex_groups if g.name in bones}
    kd = KDTree(len(body.data.vertices))
    for v in body.data.vertices:
        kd.insert(body.matrix_world @ v.co, v.index)
    kd.balance()
    for o in bpy.data.objects:
        if o.type != 'MESH':
            continue
        valid = {g.index for g in o.vertex_groups if g.name in bones}
        bad = [v for v in o.data.vertices if sum(g.weight for g in v.groups if g.group in valid) < 1e-3]
        rigid = any(k in o.name.lower() for k in RIGID_HEAD)
        log('weights', o.name, 'vertices', len(o.data.vertices), 'without a valid bone weight', len(bad), '(rigid head)' if rigid else '')
        if rigid:
            for g in list(o.vertex_groups):
                o.vertex_groups.remove(g)
            hg = o.vertex_groups.new(name='Head'); hg.add([v.index for v in o.data.vertices], 1.0, 'REPLACE')
        elif bad and o is not body:
            for v in bad:
                _, idx, _ = kd.find(o.matrix_world @ v.co)
                for g in body.data.vertices[idx].groups:
                    if g.group in bgi and g.weight > 1e-3:
                        tg = o.vertex_groups.get(bgi[g.group]) or o.vertex_groups.new(name=bgi[g.group])
                        tg.add([v.index], g.weight, 'REPLACE')
        if not any(m.type == 'ARMATURE' for m in o.modifiers):
            m = o.modifiers.new('Armature', 'ARMATURE'); m.object = rig


def build(hid):
    spec = HEROES[hid]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    AssetService.update_all_asset_lists()
    # 1. body + face shape, baked
    bm = HumanService.create_human(macro_detail_dict=spec['macro'])
    for target, weight in spec.get('targets', {}).items():
        TargetService.load_target(bm, TargetService.target_full_path(target), weight=weight)
    TargetService.bake_targets(bm)
    # 2. live face shapes: ARKit 52 + Oculus visemes (names exactly as the lip-sync expects)
    FaceService.load_targets(bm, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=True)
    keys = [k.name for k in bm.data.shape_keys.key_blocks]; log('face shape keys', len(keys), keys[:6], '...')
    # 3. rig, then body parts and clothes (rigged as they are added)
    rig = HumanService.add_builtin_rig(bm, 'mixamo')
    for sub, name in (('eyes', 'High-poly'), ('eyebrows', spec['brows']), ('eyelashes', spec.get('lashes', 'Eyelashes01')), ('teeth', 'Teeth base'),
                      ('tongue', 'Tongue01'), ('hair', spec['hair'])) + tuple(('clothes', c) for c in spec['clothes']):
        if not name:
            continue
        t = {'eyes': 'Eyes', 'eyebrows': 'Eyebrows', 'eyelashes': 'Eyelashes', 'teeth': 'Teeth', 'tongue': 'Tongue', 'hair': 'Hair', 'clothes': 'Clothes'}[sub]
        try:
            HumanService.add_mhclo_asset(asset(sub, name), bm, asset_type=t, subdiv_levels=0, material_type='MAKESKIN')
        except Exception as e:
            log('asset failed', sub, name, e)
    FaceService.interpolate_targets(bm)   # brows, lashes, teeth, tongue, eyes follow the face shapes
    # 4. skin; eyes with a real iris texture (MPFB's procedural eye shader does not survive glTF)
    HumanService.set_character_skin(asset('skins', spec['skin'], 'mhmat'), bm, skin_type='GAMEENGINE')
    eyes_dir = os.path.dirname(asset('eyes', 'High-poly'))   # .../eyes/high-poly ; the iris textures are in .../eyes/materials
    eye_png = next((p for p in (os.path.join(eyes_dir, 'materials', spec.get('eyes', 'brown') + '_eye.png'),
                                os.path.join(os.path.dirname(eyes_dir), 'materials', spec.get('eyes', 'brown') + '_eye.png')) if os.path.exists(p)), '')
    log('iris texture', eye_png or 'NOT FOUND')
    for o in bpy.data.objects:
        if o.type == 'MESH' and 'high-poly' in o.name.lower() and os.path.exists(eye_png):
            mat = bpy.data.materials.new('Human.high-poly'); mat.use_nodes = True
            nt = mat.node_tree; bsdf = nt.nodes.get('Principled BSDF'); tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(eye_png)
            nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color']); bsdf.inputs['Roughness'].default_value = 0.12
            o.data.materials.clear(); o.data.materials.append(mat)
    # 5. clean for export: no subdivision / mask modifiers, helper geometry deleted (shape keys survive vertex deletion)
    # body vertices hidden by the clothes' delete masks (tight suits would show skin poking through) are deleted with the helpers
    hide = set()
    for m in bm.modifiers:
        if m.type == 'MASK' and m.vertex_group and m.vertex_group in bm.vertex_groups:
            gi = bm.vertex_groups[m.vertex_group].index
            ing = {v.index for v in bm.data.vertices if any(g.group == gi and g.weight > 0.5 for g in v.groups)}
            hidden = ing if m.invert_vertex_group else {i for i in range(len(bm.data.vertices)) if i not in ing}
            log('mask', m.name, m.vertex_group, 'invert' if m.invert_vertex_group else '', 'hides', len(hidden))
            if m.name != 'Hide helpers':
                hide |= hidden
    for o in bpy.data.objects:
        if o.type != 'MESH':
            continue
        if o is not bm:
            log('part', o.name, 'bbox centre', [round(x, 3) for x in (sum((o.matrix_world @ Vector(c) for c in o.bound_box), Vector()) / 8)], 'mods', [(m.name, m.type) for m in o.modifiers])
        for m in list(o.modifiers):
            if m.type in ('SUBSURF', 'MASK'):
                o.modifiers.remove(m)
    eyes = {}
    for side, grp in (('Left', 'helper-l-eye'), ('Right', 'helper-r-eye')):
        gi = bm.vertex_groups[grp].index
        pts = [bm.matrix_world @ v.co for v in bm.data.vertices if any(g.group == gi and g.weight > 0.5 for g in v.groups)]
        eyes[side] = sum(pts, Vector()) / max(len(pts), 1)
    # the MakeHuman base mesh is the 13380-vertex body followed by helper geometry (eyes, teeth, joint cubes, tights / skirt / hair proxies)
    bpy.context.view_layer.objects.active = bm
    me = bm.data; bmo = bmesh.new(); bmo.from_mesh(me); bmo.verts.ensure_lookup_table()
    kill = [v for v in bmo.verts if v.index >= 13380 or v.index in hide]
    bmesh.ops.delete(bmo, geom=kill, context='VERTS'); bmo.to_mesh(me); bmo.free(); me.update()
    log('helper vertices removed', len(kill), 'body verts now', len(me.vertices))
    # 6. rig names: Mixamo names without the prefix (what TalkingHead and our animation clips use) + eye bones for the gaze
    bpy.context.view_layer.objects.active = rig; bpy.ops.object.mode_set(mode='EDIT')
    eb = rig.data.edit_bones
    for b in eb:
        b.name = b.name.replace('mixamorig:', '')
    head = eb['Head']
    for side, p in eyes.items():
        b = eb.new(side + 'Eye'); pl = rig.matrix_world.inverted() @ p
        b.head = pl; b.tail = pl + Vector((0, 0, 0.02)) if abs(rig.matrix_world.to_3x3().determinant()) > 0 else pl; b.parent = head; b.use_deform = False
    top = eb.new('HeadTop_End'); top.head = head.tail; top.tail = head.tail + (head.tail - head.head) * 0.2; top.parent = head; top.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    for o in bpy.data.objects:   # vertex groups follow the bone renames
        if o.type == 'MESH':
            for g in o.vertex_groups:
                if g.name.startswith('mixamorig:'):
                    g.name = g.name.replace('mixamorig:', '')
    rig.name = 'Armature'; rig.data.name = 'Armature'
    fix_weights(rig, bm)
    simple_materials()
    drop_cornea()
    # clothing, hair, brows and lashes are thin sheets: visible from both sides (glTF doubleSided), hair cut-outs as alpha masks
    for m in bpy.data.materials:
        m.use_backface_culling = False
        if any(k in m.name.lower() for k in ('hair', 'braid', 'bob', 'long', 'short', 'eyebrow', 'eyelash', 'ponytail', 'afro')):
            try:
                m.blend_method = 'HASHED'
            except Exception:
                pass
    # 7. export
    bpy.ops.object.select_all(action='DESELECT')
    for o in bpy.data.objects:
        if o.type in ('MESH', 'ARMATURE'):
            o.select_set(True)
    out = os.path.join(OUT, 'mh_%s.glb' % hid)
    bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', use_selection=True, export_apply=False, export_skins=True, export_morph=True,
                              export_morph_normal=False, export_animations=False, export_yup=True, export_image_format='JPEG', export_jpeg_quality=90)
    double_side(out)
    info = {'hero': hid, 'objects': [(o.name, o.type, len(o.data.vertices) if o.type == 'MESH' else len(o.data.bones),
                                      [m.name for m in o.material_slots if m.material] if o.type == 'MESH' else None) for o in bpy.data.objects if o.type in ('MESH', 'ARMATURE')],
            'height': max((rig.matrix_world @ b.head_local).z for b in rig.data.bones), 'eyes': {k: list(v) for k, v in eyes.items()}}
    json.dump(info, open(out.replace('.glb', '.json'), 'w'), indent=1)
    log('exported', out, '%.1f MB' % (os.path.getsize(out) / 1e6)); log(json.dumps(info)[:1500])


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    for h in (args or list(HEROES)):
        build(h)
