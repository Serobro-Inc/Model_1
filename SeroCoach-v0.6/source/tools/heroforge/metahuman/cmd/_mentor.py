# mh_server helper, exec'd first by the cmd/*.py (exec(open(<cmd>/_mentor.py).read(), globals())): current mentor from Saved/mentor.txt (one word, default nova) -> ids / paths
import os
_f = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/SeroMentors/Saved/mentor.txt'; _b = open(_f, 'rb').read() if os.path.exists(_f) else b''
MID = (_b.decode('utf-16' if _b[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', 'ignore').split() or ['nova'])[0].lower()   # PowerShell writes UTF-16 / BOMs
CAP = MID.capitalize(); UP = MID.upper(); NAME = 'MH_' + CAP
EXPORT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
CHAR_PATH = '/Game/Mentors/' + NAME; UNP = '/Game/Mentors/Unpacked/' + NAME
SPEECH = '/Game/Mentors/Speech/' + CAP; MOTION = '/Game/Mentors/Motion/' + CAP
LOOK_LEVEL = '/Game/Mentors/Stage/L_NovaLook2' if MID == 'nova' else '/Game/Mentors/Stage/L_%sLook' % CAP   # nova keeps its existing level
