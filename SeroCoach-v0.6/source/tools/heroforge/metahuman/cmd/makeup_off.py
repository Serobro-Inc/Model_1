# mh_server command: switch off the Creator's own make-up layers (foundation / concealer, eyes, blush, lips): the painted make-up
# texture (mh_paint_makeup.py) carries the whole look; the Creator's layers were applied on top of it and doubled it.
m = NOVA.get_editor_property('makeup_settings') if hasattr(NOVA, 'makeup_settings') else unreal.MetaHumanCharacterMakeupSettings()
f = m.foundation; f.apply_foundation = False; f.concealer = 0.0; f.intensity = 0.0; m.foundation = f
e = m.eyes; e.type = getattr(unreal.MetaHumanCharacterEyeMakeupType, 'NONE', e.type); e.opacity = 0.0; m.eyes = e
b = m.blush; b.type = getattr(unreal.MetaHumanCharacterBlushMakeupType, 'NONE', b.type); b.intensity = 0.0; m.blush = b
l = m.lips; l.type = getattr(unreal.MetaHumanCharacterLipsMakeupType, 'NONE', l.type); l.opacity = 0.0; m.lips = l
mh.commit_makeup_settings(NOVA, m)
print('makeup off:', m.foundation.apply_foundation, m.eyes.type, m.blush.type, m.lips.type)
print('save', unreal.EditorAssetLibrary.save_loaded_asset(NOVA))
