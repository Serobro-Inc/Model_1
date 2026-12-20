"""Start the Sero Coach simulator server and open Chrome as an app window.

  python run_sim.py            start server + open Chrome --app window
  python run_sim.py --no-open  server only
  python run_sim.py --mock     force offline canned turns (SERO_MOCK=1)
"""
import os, subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def find_chrome():
    cands = [os.path.expandvars(p) for p in (
        r'%ProgramFiles%\Google\Chrome\Application\chrome.exe',
        r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe',
        r'%LocalAppData%\Google\Chrome\Application\chrome.exe',
        r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe')]
    cands += ['/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    return next((p for p in cands if os.path.isfile(p)), None)


def open_app(url):
    for _ in range(50):
        try:
            urllib.request.urlopen(url + 'api/info', timeout=1).read(); break
        except Exception:
            time.sleep(0.2)
    exe = find_chrome()
    prof = os.path.join(HERE, 'data', 'chrome-profile')
    if exe:
        # --force_high_performance_gpu: laptops give Chrome the power-saving (integrated) GPU by default; the 3D mentor needs the
        # discrete one. Only this window's own Chrome instance (separate profile) is affected.
        subprocess.Popen([exe, '--app=' + url, '--user-data-dir=' + prof, '--window-size=1400,900', '--force_high_performance_gpu',
                          '--use-fake-ui-for-media-stream' if '--auto-cam' in sys.argv else '--no-first-run'])
    else:
        import webbrowser
        webbrowser.open(url)


def main():
    if '--mock' in sys.argv:
        os.environ['SERO_MOCK'] = '1'
    sys.path.insert(0, HERE)
    import server
    url = 'http://127.0.0.1:%d/' % server.PORT
    if '--no-open' not in sys.argv:
        threading.Thread(target=open_app, args=(url,), daemon=True).start()
    server.main()


if __name__ == '__main__':
    main()
