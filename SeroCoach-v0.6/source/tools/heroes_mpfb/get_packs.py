"""Download the free MakeHuman asset packs the heroes use and unpack them into MPFB's data folder (portable Blender).
Licences: CC0 (public domain) unless marked; CC-BY packs are credited in models/blender/CREDITS.txt."""
import os, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
DL = os.path.join(PKG, 'models', 'blender', 'packs')
DATA = os.path.join(PKG, 'models', 'blender', 'blender-4.5.9-windows-x64', 'portable', 'extensions', '.user', 'user_default', 'mpfb', 'data')
F = 'https://files.makehumancommunity.org/'
PACKS = {   # name: (url, licence)
    'visemes01': (F + 'functional/visemes01.zip', 'CC0'), 'visemes02': (F + 'functional/visemes02.zip', 'CC0'), 'faceunits01': (F + 'functional/faceunits01.zip', 'CC0'),
    'skins01': (F + 'asset_packs/skins01/skins01_cc0.zip', 'CC0'), 'skins02': (F + 'asset_packs/skins02/skins02_cc0.zip', 'CC0'), 'skins03': (F + 'asset_packs/skins03/skins03_cc0.zip', 'CC0'),
    'hair01': (F + 'asset_packs/hair01/hair01_cc0.zip', 'CC0'), 'hair02': (F + 'asset_packs/hair02/hair02_ccby.zip', 'CC-BY'), 'hair03': (F + 'asset_packs/hair03/hair03_ccby.zip', 'CC-BY'),
    'masks01': (F + 'asset_packs/masks01/masks01_cc0.zip', 'CC0'), 'masks02': (F + 'asset_packs/masks02/masks02_ccby.zip', 'CC-BY'),
    'gloves01': (F + 'asset_packs/gloves01/gloves01_cc0.zip', 'CC0'), 'shoes01': (F + 'asset_packs/shoes01/shoes01_cc0.zip', 'CC0'),
    'eyebrows01': (F + 'asset_packs/eyebrows01/eyebrows01_cc0.zip', 'CC0'), 'eyelashes01': (F + 'asset_packs/eyelashes01/eyelashes01_cc0.zip', 'CC0'),
}
os.makedirs(DL, exist_ok=True); credits = []
for name, (url, lic) in PACKS.items():
    zp = os.path.join(DL, name + '.zip')
    if not os.path.exists(zp):
        urllib.request.urlretrieve(url, zp)
    z = zipfile.ZipFile(zp); z.extractall(DATA)
    print('%-12s %-6s %5.1f MB  %d files' % (name, lic, os.path.getsize(zp) / 1e6, len(z.namelist())), flush=True)
    if lic != 'CC0':
        credits.append('%s (%s): %s - MakeHuman community asset pack, see the pack page for the authors' % (name, lic, url))
open(os.path.join(PKG, 'models', 'blender', 'CREDITS.txt'), 'w').write(
    'Free assets used to build the heroes (MakeHuman / MPFB community asset packs)\nCC0 packs: public domain.\n\n' + '\n'.join(credits) + '\n')
print('data folders:', sorted(os.listdir(DATA)))
