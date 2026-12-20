# Encodes a rendered clip (export/<id>/clips/<name>/<name>.####.png, RGBA) to <name>.webm (VP9 with alpha, 1080x1920: the app's AR overlay in
# Chrome / Android WebView) and <name>.mp4 (H.264 on black, 720x1280, faststart: fallback for players without alpha). An optional
# <id>/phrases/<name>.wav is muxed in (lip-synced phrase clips).
#   python mh_clip_encode.py <name> [fps] [id] [--pingpong]   (--pingpong: loops play forward then backward, so they repeat seamlessly)
import sys, glob, subprocess, imageio_ffmpeg
PP = '--pingpong' in sys.argv; av = [a for a in sys.argv[1:] if a != '--pingpong']
name = av[0]; fps = (av[1:] or ['30'])[0]; mid = (av[2:] or ['nova'])[0]
D = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/clips/' % mid
n = len(glob.glob(D + name + '/' + name + '.*.png')); print('frames', n)
import os
FF = imageio_ffmpeg.get_ffmpeg_exe(); src = ['-framerate', fps, '-start_number', '0', '-i', D + name + '/' + name + '.%04d.png']
if PP:   # frame list 0..n-1, n-2..1 through the concat demuxer (an ffmpeg 'reverse' filter would hold every 1440x2560 frame in memory)
    fr = sorted(glob.glob(D + name + '/' + name + '.*.png')); order = fr + fr[-2:0:-1]
    with open(D + name + '_pp.txt', 'w') as f:
        for p in order: f.write("file '%s'\nduration %.6f\n" % (p.replace(os.sep, '/'), 1.0 / float(fps)))
        f.write("file '%s'\n" % order[-1].replace(os.sep, '/'))
    src = ['-f', 'concat', '-safe', '0', '-i', D + name + '_pp.txt', '-r', fps]
wav = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/phrases/%s.wav' % (mid, name.replace('say_', ''))
aud = ['-i', wav] if name.startswith('say_') and os.path.exists(wav) else []
# one decode of the (large) PNG frames feeds both encoders: VP9 + alpha at 1080x1920, H.264 on black at 720x1280
# sizes follow the source's aspect (full-body clips 9:16, close-up clips 3:4): webm <= 1080 wide, mp4 <= 720 wide, even dimensions
from PIL import Image as _Im
_fw, _fh = _Im.open(sorted(glob.glob(D + name + '/' + name + '.*.png'))[0]).size
ev = lambda x: int(round(x / 2)) * 2
WW = min(1080, _fw); WH = ev(_fh * WW / _fw); MW = min(720, _fw); MH = ev(_fh * MW / _fw)
fc = '[0:v]scale=%d:%d:flags=lanczos,split=2[a][m];color=black:s=%dx%d[bg];[m]scale=%d:%d[ms];[bg][ms]overlay=format=auto:shortest=1,format=yuv420p[h]' % (WW, WH, MW, MH, MW, MH)
subprocess.run([FF, '-y', '-loglevel', 'error'] + src + aud + ['-filter_complex', fc,
                '-map', '[a]'] + (['-map', '1:a'] if aud else []) + ['-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-b:v', '0', '-crf', '30', '-row-mt', '1',
                '-auto-alt-ref', '0', '-deadline', 'good', '-cpu-used', '5', '-tile-columns', '2', '-threads', '8'] + (['-c:a', 'libopus', '-b:a', '96k', '-shortest'] if aud else []) + [D + name + '.webm',
                '-map', '[h]'] + (['-map', '1:a'] if aud else []) + ['-c:v', 'libx264', '-crf', '20', '-preset', 'medium', '-movflags', '+faststart']
               + (['-c:a', 'aac', '-b:a', '128k', '-shortest'] if aud else []) + [D + name + '.mp4'], check=True)
print('wrote', D + name + '.webm / .mp4')
