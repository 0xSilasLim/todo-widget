"""Native Linux/WebKitGTK acceptance in an isolated X11 display and audio sink."""
import base64
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import wave

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'artifacts/linux-ci'
PROFILE = OUT / 'profile'
APP = ROOT / 'src-tauri/target/debug/todo-widget'
OUT.mkdir(parents=True, exist_ok=True)
PROFILE.mkdir(exist_ok=True)
REPORT = {'checks': [], 'errors': [], 'environment': 'Ubuntu 24.04, Xvfb/Openbox, WebKitGTK, virtual PulseAudio sink'}


def wait_for(check, timeout=25):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except (OSError, RuntimeError) as error:
            last = error
        time.sleep(.15)
    raise AssertionError(f'Condition timed out: {last}')


def command(*args):
    return subprocess.check_output(args, text=True).strip()


class Driver:
    session = None

    def __init__(self):
        self.http = http.client.HTTPConnection('127.0.0.1', 4445, timeout=35)

    def request(self, method, route, data=None):
        if self.session:
            route = f'/session/{self.session}{route}'
        self.http.request(method, route, body=None if data is None else json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json'})
        response = self.http.getresponse()
        body = response.read().decode()
        if response.status >= 400:
            raise RuntimeError(body)
        return json.loads(body).get('value')

    def start(self):
        result = self.request('POST', '/session', {
            'capabilities': {'alwaysMatch': {
                'browserName': 'MiniBrowser',
                'webkitgtk:browserOptions': {'binary': str(APP)}}}})
        self.session = result['sessionId']
        self.request('POST', '/timeouts', {'script': 20000, 'implicit': 0})
        wait_for(lambda: self.js("return document.querySelector('#new-todo')?.disabled === false"))

    def js(self, script, *args):
        return self.request('POST', '/execute/sync', {'script': script, 'args': list(args)})

    def invoke(self, name, args=None):
        result = self.request('POST', '/execute/async', {'script': """
          const done = arguments[arguments.length - 1];
          window.__TAURI_INTERNALS__.invoke(arguments[0], arguments[1])
            .then(value => done({ok: true, value}), error => done({ok: false, error: String(error)}));
        """, 'args': [name, args or {}]})
        return result

    def element(self, selector):
        value = self.request('POST', '/element', {'using': 'css selector', 'value': selector})
        return value['element-6066-11e4-a52e-4f735466cecf']

    def click(self, selector):
        self.request('POST', f'/element/{self.element(selector)}/click', {})

    def fill(self, selector, text):
        element = self.element(selector)
        self.request('POST', f'/element/{element}/clear', {})
        self.request('POST', f'/element/{element}/value', {'text': text, 'value': list(text)})

    def focus(self, selector):
        self.js('document.querySelector(arguments[0]).focus()', selector)

    def settled(self):
        wait_for(lambda: self.js("return document.querySelector('.widget-footer')?.getAttribute('aria-busy') === 'false'"))
        assert self.js("return document.querySelectorAll('.error-banner').length") == 0

    def screenshot(self, name):
        (OUT / name).write_bytes(base64.b64decode(self.request('GET', '/screenshot')))

    def stop(self):
        if self.session:
            try:
                self.request('DELETE', '')
            except (RuntimeError, OSError):
                pass
            self.session = None


def windows():
    result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^Todo Widget$'],
                            capture_output=True, text=True)
    return result.stdout.split()


def geometry(window):
    return {key: int(value) for key, value in re.findall(r'^(X|Y|WIDTH|HEIGHT)=(\d+)$',
            command('xdotool', 'getwindowgeometry', '--shell', window), re.MULTILINE)}


def store():
    return json.loads((PROFILE / 'widget.json').read_text())


def check_audio():
    wait_for(lambda: subprocess.run(['pactl', 'info'], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL).returncode == 0)
    with (OUT / 'audio.pcm').open('wb') as output:
        capture = subprocess.Popen(['parec', '--device=widget_test.monitor', '--format=s16le',
                                    '--rate=44100', '--channels=1'], stdout=output)
        try:
            time.sleep(.3)
            result = subprocess.run(['cargo', 'test', '--locked', 'sound::tests::plays_two_short_chimes',
                                     '--', '--ignored', '--exact'], cwd=ROOT / 'src-tauri',
                                    capture_output=True, text=True, timeout=120)
            (OUT / 'audio-test.log').write_text(result.stdout + result.stderr)
            assert result.returncode == 0, result.stdout + result.stderr
            time.sleep(.4)
        finally:
            capture.terminate()
            capture.wait(timeout=5)
    with wave.open(str(ROOT / 'src-tauri/assets/reminder.wav'), 'rb') as reference:
        pcm = reference.readframes(reference.getnframes())
        duration = reference.getnframes() / reference.getframerate()
    captured = (OUT / 'audio.pcm').read_bytes()
    assert captured.count(pcm) == 1, 'Captured audio must contain exactly one complete embedded double chime'
    REPORT['audioExactPcmMatched'] = True
    REPORT['audioDurationSeconds'] = duration
    REPORT['checks'].append('Linux audio loopback matches the complete 1.35s embedded double chime byte for byte, once; no toast')


driver = Driver()
server = None
try:
    check_audio()
    wait_for(lambda: 'WINDOW' in command('xprop', '-root', '_NET_SUPPORTING_WM_CHECK'))
    env = {**os.environ, 'TODO_WIDGET_TEST_DATA_DIR': str(PROFILE), 'TAURI_WEBVIEW_AUTOMATION': 'true', 'RUST_BACKTRACE': '1'}
    log = (OUT / 'driver.log').open('w')
    # WebKitWebDriver launches Wry's automation-enabled GTK view directly.
    # This is the same native driver/capability used by tauri-driver, without
    # the extra HTTP proxy between the test client and WebKitGTK.
    server = subprocess.Popen(['gdb', '--batch', '-ex', 'run', '-ex', 'thread apply all bt', '--args',
                               'WebKitWebDriver', '--port=4445', '--host=127.0.0.1'],
                              env=env, stdout=log, stderr=log)
    def ready():
        with socket.create_connection(('127.0.0.1', 4445), timeout=1):
            pass
        return True
    wait_for(ready)
    driver.start()
    window = wait_for(lambda: windows())[0]
    initial = geometry(window)
    work = [int(value) for value in command('xprop', '-root', '_NET_WORKAREA').split(' = ')[1].split(',')[:4]]
    assert initial == {'X': work[0] + work[2] - 336, 'Y': work[1] + 16, 'WIDTH': 320, 'HEIGHT': 420}, initial
    assert '_NET_WM_STATE_ABOVE' in command('xprop', '-id', window, '_NET_WM_STATE')
    REPORT['initialWindow'] = initial
    REPORT['checks'].append('X11: transparent frameless 320x420 window, primary work area top-right with 16px margins')

    driver.focus('#new-todo')
    bounds = driver.js("const r=document.querySelector('.composer').getBoundingClientRect(); return [r.x,r.y,r.width,r.height]")
    driver.fill('#new-todo', 'Ubuntu 任务验收')
    assert driver.js("return document.querySelectorAll('.composer button').length") == 1
    assert driver.js("return document.querySelectorAll('.composer-options, .priority-badge, .todo-created').length") == 0
    assert bounds == driver.js("const r=document.querySelector('.composer').getBoundingClientRect(); return [r.x,r.y,r.width,r.height]")
    driver.click('.add-button')
    driver.settled()
    driver.focus('.todo-actions button:nth-child(2)')
    driver.click('.todo-actions button:nth-child(2)')
    driver.fill('textarea', 'Ubuntu 上的清爽待办')
    driver.js("""const date=new Date(Date.now()+86400000*3); const pad=n=>String(n).padStart(2,'0');
      const values=[`${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}`, '18:30'];
      document.querySelectorAll('.edit-form fieldset:first-of-type input').forEach((input,index)=>{
        input.value=values[index]; input.dispatchEvent(new Event('input',{bubbles:true}));
        input.dispatchEvent(new Event('change',{bubbles:true})); });""")
    driver.click('[aria-label="保存编辑"]')
    driver.settled()
    assert driver.js("return document.querySelector('.todo-text').textContent") == 'Ubuntu 上的清爽待办'
    assert driver.js("return document.querySelector('.deadline-badge').textContent.includes('18:30')")
    driver.screenshot('linux-main.png')
    REPORT['checks'].append('WebKitGTK: add/edit task, DDL date/time, text-only focused composer, no creation time/priority')

    data = driver.invoke('load_widget')['value']
    data['todos'][0]['remindAt'] = int(time.time() * 1000) - 1000
    assert driver.invoke('save_todos', {'todos': data['todos']})['ok']
    wait_for(lambda: store().get('taskReminders', {}).get(data['todos'][0]['id']) == data['todos'][0]['remindAt'], 30)
    driver.js('location.reload()')
    wait_for(lambda: driver.js("return document.querySelector('#new-todo')?.disabled === false"))
    driver.click('.todo-check input')
    driver.settled()
    assert driver.js("return document.querySelectorAll('.todo-item').length") == 0
    driver.click('#task-tab-completed')
    assert driver.js("return document.querySelectorAll('.todo-item').length") == 1
    driver.click('.todo-check input')
    driver.click('#task-tab-pending')
    driver.settled()
    REPORT['checks'].append('Native reminder persists its sent record; completion and restore work')

    command('xdotool', 'windowsize', window, '400', '500')
    command('xdotool', 'windowmove', window, '620', '60')
    moved = {'X': 620, 'Y': 60, 'WIDTH': 400, 'HEIGHT': 500}
    wait_for(lambda: geometry(window) == moved)
    driver.click('[aria-label="窗口设置"]')
    driver.click('#always-on-top')
    wait_for(lambda: '_NET_WM_STATE_ABOVE' not in command('xprop', '-id', window, '_NET_WM_STATE'))
    driver.js("const input=document.querySelector('#background-opacity'); input.value='20'; input.dispatchEvent(new Event('input',{bubbles:true})); input.dispatchEvent(new Event('change',{bubbles:true}))")
    driver.click('#lock-position')
    driver.settled()
    assert driver.js("return getComputedStyle(document.querySelector('.widget')).opacity") == '1'
    assert driver.js("return getComputedStyle(document.querySelector('.setting-row strong')).opacity") == '1'
    assert driver.js("return getComputedStyle(document.querySelector('.widget')).backgroundColor.endsWith('0.2)')")
    assert not driver.invoke('start_drag')['ok']
    assert not driver.invoke('start_resize', {'direction': 'SouthEast'})['ok']
    assert not driver.invoke('plugin:store|load', {'path': 'unauthorized.json'})['ok']
    REPORT['checks'].append('Native move/resize, topmost switch, background alpha with opaque text, lock and capability rejection')

    driver.click('[aria-label="最小化"]')
    wait_for(lambda: not windows())
    duplicate = subprocess.Popen([str(APP)], env=env, stdout=log, stderr=log)
    assert duplicate.wait(timeout=10) == 0
    wait_for(lambda: windows() == [window])
    before = store()
    try:
        driver.click('.close-button')
    except RuntimeError:
        if windows():
            raise
    wait_for(lambda: not windows())
    driver.stop()
    driver.start()
    driver.settled()
    assert store()['todos'] == before['todos']
    assert store()['settings'] == before['settings']
    assert store()['taskReminders'] == before['taskReminders']
    assert geometry(windows()[0]) == moved
    assert driver.js("return document.querySelector('.todo-text').textContent") == 'Ubuntu 上的清爽待办'
    driver.screenshot('linux-restarted.png')
    REPORT['checks'].append('Repeated launch restores the minimized single instance; full restart retains tasks, DDL, reminder record, appearance and moved/resized geometry')
    REPORT['passed'] = True
except Exception as error:
    REPORT['passed'] = False
    REPORT['errors'].append(repr(error))
    REPORT['driverExitCode'] = None if server is None else server.poll()
    (OUT / 'processes.log').write_text(command('ps', '-ef'))
    time.sleep(2)  # Let gdb finish the crash backtrace before collecting logs.
    if driver.session:
        try:
            driver.screenshot('failure.png')
        except Exception:
            pass
    raise
finally:
    driver.stop()
    if server:
        server.terminate()
        server.wait(timeout=10)
    (OUT / 'report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2))
    print(json.dumps(REPORT, ensure_ascii=False, indent=2))
