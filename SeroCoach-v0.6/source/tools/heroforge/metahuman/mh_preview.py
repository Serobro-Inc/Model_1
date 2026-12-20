# Blender preview of an assembled MetaHuman mentor (models/unreal/export/<id>/assembled, from mh_assemble.py + mh_export_built.py):
# face + body skeletal meshes with the baked skin textures, hair/beard/eyebrow cards with alpha from their atlases. Renders a face
# close-up and a full-body shot into <export>/preview and saves <id>_preview.blend.
#   blender -b -P mh_preview.py -- <id> [hair hex colour]
import bpy, sys, os
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
MID = args[0] if args else 'titan'
HAIR = args[1] if len(args) > 1 else '2a2118'
A = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled/' % MID
PRE = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/preview/' % MID
name = 'MH_' + MID.capitalize()

bpy.ops.wm.read_factory_settings(use_empty=True)


def imp(path):   # keeps LOD0 only (the FBX carries all LODs as separate meshes)
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
    for o in new:
        if '_LOD' in o.name and not o.name.split('_LOD')[-1].startswith('0'): bpy.data.objects.remove(o)
    return [o for o in bpy.data.objects if o not in before and o.type == 'MESH']


face = imp(A + 'Face/SKM_%s_FaceMesh.fbx' % name)
body = imp(A + 'Body/SKM_%s_BodyMesh.fbx' % name)
grooms = {}
for f in sorted(os.listdir(A + 'Grooms')):
    if f.endswith('.fbx'): grooms[f.split('_Card')[0]] = imp(A + 'Grooms/' + f)
for o in face + body:
    used = sorted({p.material_index for p in o.data.polygons})
    print('mesh', o.name, len(o.data.vertices), [(i, o.data.materials[i].name, sum(1 for p in o.data.polygons if p.material_index == i)) for i in used])


def img(rel, data=False):
    p = A + rel
    if not os.path.exists(p): print('missing', rel); return None
    i = bpy.data.images.load(p, check_existing=True)
    if data: i.colorspace_settings.name = 'Non-Color'
    return i


def node_mat(mat):
    mat.use_nodes = True; nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); b = nt.nodes.new('ShaderNodeBsdfPrincipled'); nt.links.new(b.outputs[0], out.inputs[0])
    return nt, b


def tex(nt, image, to, out=0):
    t = nt.nodes.new('ShaderNodeTexImage'); t.image = image; nt.links.new(t.outputs[out], to); return t


def skin(mat, bc, n, srmf):
    nt, b = node_mat(mat)
    if bc: tex(nt, bc, b.inputs['Base Color'])
    if n:
        nm = nt.nodes.new('ShaderNodeNormalMap'); tex(nt, n, nm.inputs['Color']); nt.links.new(nm.outputs[0], b.inputs['Normal'])
    if srmf:   # MetaHuman SRMF: R specular, G roughness
        sp = nt.nodes.new('ShaderNodeSeparateColor'); tex(nt, srmf, sp.inputs[0]); nt.links.new(sp.outputs[1], b.inputs['Roughness'])
    b.inputs['Subsurface Weight'].default_value = 0.2; b.inputs['Subsurface Radius'].default_value = (1.0, 0.35, 0.2)
    b.inputs['Subsurface Scale'].default_value = 0.003


def eye(mat, sclera, iris):   # MetaHuman eye: iris texture scaled into the grey disc at the sclera UV centre
    nt, b = node_mat(mat); b.inputs['Roughness'].default_value = 0.03; b.inputs['Coat Weight'].default_value = 1.0
    uv = nt.nodes.new('ShaderNodeTexCoord')
    sub = nt.nodes.new('ShaderNodeVectorMath'); sub.operation = 'SUBTRACT'; sub.inputs[1].default_value = (0.5, 0.5, 0)
    nt.links.new(uv.outputs['UV'], sub.inputs[0])
    sc = nt.nodes.new('ShaderNodeVectorMath'); sc.operation = 'MULTIPLY_ADD'; sc.inputs[1].default_value = (2.4, 2.4, 1); sc.inputs[2].default_value = (0.5, 0.5, 0)
    nt.links.new(sub.outputs[0], sc.inputs[0])
    ln = nt.nodes.new('ShaderNodeVectorMath'); ln.operation = 'LENGTH'; nt.links.new(sub.outputs[0], ln.inputs[0])
    mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.205; mr.inputs['From Max'].default_value = 0.185
    nt.links.new(ln.outputs['Value'], mr.inputs['Value'])
    ts = nt.nodes.new('ShaderNodeTexImage'); ts.image = sclera; ti = nt.nodes.new('ShaderNodeTexImage'); ti.image = iris; ti.extension = 'EXTEND'
    nt.links.new(sc.outputs[0], ti.inputs['Vector'])
    mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'
    nt.links.new(mr.outputs['Result'], mx.inputs['Factor']); nt.links.new(ts.outputs[0], mx.inputs[6]); nt.links.new(ti.outputs[0], mx.inputs[7])
    nt.links.new(mx.outputs[2], b.inputs['Base Color'])


def hidden(mat):
    nt, b = node_mat(mat); b.inputs['Alpha'].default_value = 0.0; mat.blend_method = 'HASHED'


def simple(mat, color=None, image=None, rough=0.4, alpha_img=None):
    nt, b = node_mat(mat); b.inputs['Roughness'].default_value = rough
    if image: tex(nt, image, b.inputs['Base Color'])
    elif color: b.inputs['Base Color'].default_value = color


# face LOD0 sections in MetaHuman order (the FBX material names are shifted by one slot, so map by position):
# 0 skin, 1 teeth, 2 saliva, 3 eye L, 4 eye R, 5 eye shell, 6 eyelashes, 7 eye edge, 8 cartilage
FACE_SLOTS = ['skin', 'teeth', 'hide', 'eyeL', 'eyeR', 'hide', 'lashes', 'hide', 'hide']
for o in face:
    for i, kind in enumerate(FACE_SLOTS[:len(o.data.materials)]):
        m = bpy.data.materials.new('face_%d_%s' % (i, kind)); o.data.materials[i] = m
        if kind == 'skin': skin(m, img('Face/Baked/T_Head_LOD1_BC.tga'), img('Face/Baked/T_Head_LOD1_N.tga', True), img('Face/Baked/T_Head_LOD1_SRMF.tga', True))
        elif kind == 'teeth': skin(m, img('Face/Baked/T_Teeth_BC.tga'), img('Face/Baked/T_Teeth_N.tga', True), None)
        elif kind == 'eyeL': eye(m, img('Face/Baked/T_EyeScleraL_BC.tga'), img('Face/Baked/T_EyeIrisL_BC.tga'))
        elif kind == 'eyeR': eye(m, img('Face/Baked/T_EyeScleraR_BC.tga'), img('Face/Baked/T_EyeIrisR_BC.tga'))
        elif kind == 'lashes': simple(m, color=(0.02, 0.015, 0.01, 1), rough=0.6)
        else: hidden(m)
for o in body:
    for m in o.data.materials: skin(m, img('Body/Baked/T_Body_BC.tga'), img('Body/Baked/T_Body_N.tga', True), img('Body/Baked/T_Body_SRMF.tga', True))

hc = tuple(int(HAIR[i:i + 2], 16) / 255 for i in (0, 2, 4)); hc = tuple(c ** 2.2 for c in hc) + (1,)
for g, objs in grooms.items():
    atlas = img('Grooms/Textures/%s_CardsAtlas_Attribute.tga' % g, True)
    for o in objs:
        for i, m in enumerate(o.data.materials):
            mat = bpy.data.materials.new('hair_' + g); o.data.materials[i] = mat
            nt, b = node_mat(mat); b.inputs['Base Color'].default_value = hc; b.inputs['Roughness'].default_value = 0.45
            b.inputs['Coat Weight'].default_value = 0.0; mat.blend_method = 'HASHED'
            if atlas:
                sp = nt.nodes.new('ShaderNodeSeparateColor'); tex(nt, atlas, sp.inputs[0]); nt.links.new(sp.outputs[0], b.inputs['Alpha'])
        print('groom', g, len(objs[0].data.vertices) if objs else 0)

# framing
meshes = face + body
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
zmin = min(p.z for p in pts); zmax = max(p.z for p in pts); h = zmax - zmin
hp = [o.matrix_world @ Vector(c) for o in face for c in o.bound_box]; hcen = sum(hp, Vector()) / len(hp)
print('height %.2f head %s' % (h, tuple(round(x, 3) for x in hcen)))
front = -1
sc = bpy.context.scene
sc.render.engine = 'CYCLES'; sc.cycles.samples = 160; sc.cycles.use_denoising = True
try:
    pr = bpy.context.preferences.addons['cycles'].preferences; pr.compute_device_type = 'OPTIX'; pr.get_devices()
    for d in pr.devices: d.use = True
    sc.cycles.device = 'GPU'
except Exception as e: print('gpu', e)
sc.render.resolution_x, sc.render.resolution_y = 1024, 1280; sc.view_settings.view_transform = 'AgX'
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.05, 0.055, 0.065, 1)
s = h / 1.8


def light(nm, off, energy, size, col=(1, 1, 1)):
    l = bpy.data.lights.new(nm, 'AREA'); l.energy = energy * s * s; l.size = size * s; l.color = col
    o = bpy.data.objects.new(nm, l); sc.collection.objects.link(o); o.location = hcen + Vector(off) * s
    o.rotation_euler = (hcen - o.location).to_track_quat('-Z', 'Y').to_euler()


light('key', (-0.9, front * 1.2, 0.5), 160, 1.0, (1.0, 0.95, 0.88))
light('fill', (1.1, front * 0.9, 0.0), 45, 1.6, (0.88, 0.94, 1.0))
light('rim', (0.7, -front * 1.0, 0.7), 220, 0.6)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam


def shot(target, dist, lens, path):
    cam.data.lens = lens; cam.location = target + Vector((0.12 * dist, front * dist, 0.02 * dist))
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = path; bpy.ops.render.render(write_still=True)


os.makedirs(PRE, exist_ok=True)
shot(hcen + Vector((0, 0, 0.02 * s)), 0.95 * s, 85, PRE + '%s_face.png' % MID)
shot(Vector((hcen.x, hcen.y, zmin + h * 0.5)), 3.6 * s, 50, PRE + '%s_body.png' % MID)
bpy.ops.wm.save_as_mainfile(filepath=PRE + '%s_preview.blend' % MID)
print('done')
