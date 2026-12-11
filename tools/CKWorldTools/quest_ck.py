"""Bounded Win32 commands for the installed CK's native quest workflow.

Uses documented control messages, not accessibility, key timing, or engine
addresses. Every operation selects the exact installed process and quest/plugin.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path

GAME = Path(__file__).resolve().parents[2]
U = C.WinDLL('user32', use_last_error=True)
K = C.WinDLL('kernel32', use_last_error=True)
CALLBACK = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def api(lib, name, result, *args):
    function = getattr(lib, name)
    function.restype, function.argtypes = result, args
    return function


api(U, 'EnumWindows', W.BOOL, CALLBACK, W.LPARAM)
api(U, 'EnumChildWindows', W.BOOL, W.HWND, CALLBACK, W.LPARAM)
api(U, 'GetWindowThreadProcessId', W.DWORD, W.HWND, C.POINTER(W.DWORD))
api(U, 'GetWindowTextW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
api(U, 'GetClassNameW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
api(U, 'GetDlgCtrlID', C.c_int, W.HWND)
api(U, 'GetDlgItem', W.HWND, W.HWND, C.c_int)
api(U, 'GetParent', W.HWND, W.HWND)
api(U, 'SetForegroundWindow', W.BOOL, W.HWND)
api(U, 'IsWindow', W.BOOL, W.HWND)
api(U, 'IsWindowVisible', W.BOOL, W.HWND)
api(U, 'IsWindowEnabled', W.BOOL, W.HWND)
api(U, 'SendMessageTimeoutW', C.c_size_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.POINTER(C.c_size_t))
api(U, 'PostMessageW', W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
api(U, 'GetMenu', W.HMENU, W.HWND)
api(U, 'GetSubMenu', W.HMENU, W.HMENU, C.c_int)
api(U, 'GetMenuItemCount', C.c_int, W.HMENU)
api(U, 'GetMenuItemID', W.UINT, W.HMENU, C.c_int)
api(U, 'GetMenuStringW', C.c_int, W.HMENU, W.UINT, W.LPWSTR, C.c_int, W.UINT)
api(K, 'OpenProcess', W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
api(K, 'CloseHandle', W.BOOL, W.HANDLE)
api(K, 'QueryFullProcessImageNameW', W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
api(K, 'VirtualAllocEx', C.c_void_p, W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD, W.DWORD)
api(K, 'VirtualFreeEx', W.BOOL, W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD)
api(K, 'WriteProcessMemory', W.BOOL, W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t))
api(K, 'ReadProcessMemory', W.BOOL, W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t))


class LVITEM(C.Structure):
    _fields_ = [('mask', W.UINT), ('item', C.c_int), ('sub', C.c_int), ('state', W.UINT), ('stateMask', W.UINT),
                ('text', C.c_void_p), ('textMax', C.c_int), ('image', C.c_int), ('param', W.LPARAM)]


class TCITEM(C.Structure):
    _fields_ = [('mask', W.UINT), ('state', W.DWORD), ('stateMask', W.DWORD), ('text', C.c_void_p),
                ('textMax', C.c_int), ('image', C.c_int), ('param', W.LPARAM)]


def windows(parent=None):
    result = []
    callback = CALLBACK(lambda hwnd, _: result.append(hwnd) or True)
    if parent is None: U.EnumWindows(callback, 0)
    else: U.EnumChildWindows(parent, callback, 0)
    return result


def caption(hwnd):
    value = C.create_unicode_buffer(2048)
    U.GetWindowTextW(hwnd, value, len(value))
    return value.value


def classname(hwnd):
    value = C.create_unicode_buffer(256)
    U.GetClassNameW(hwnd, value, len(value))
    return value.value


class Editor:
    def __init__(self):
        candidates = []
        for hwnd in windows():
            if not caption(hwnd).startswith('Creation Kit Fallout 4'):
                continue
            pid = W.DWORD()
            U.GetWindowThreadProcessId(hwnd, C.byref(pid))
            process = K.OpenProcess(0x1000 | 0x38, False, pid.value)
            if not process: continue
            path, size = C.create_unicode_buffer(32768), W.DWORD(32768)
            if K.QueryFullProcessImageNameW(process, 0, path, C.byref(size)) and Path(path.value).resolve() == (GAME / 'CreationKit.exe').resolve():
                candidates.append((hwnd, pid.value, process))
            else: K.CloseHandle(process)
        if len(candidates) != 1:
            for _, _, process in candidates: K.CloseHandle(process)
            raise ValueError('Open exactly one copy of this installation of Creation Kit')
        self.main, self.pid, self.process = candidates[0]
        self.remote = K.VirtualAllocEx(self.process, None, 16384, 0x3000, 4)
        self.timed_out = False
        if not self.remote:
            K.CloseHandle(self.process)
            raise OSError('Cannot allocate a native control-message buffer')

    def close(self):
        # A timed-out UI message may still be using its pointer. In that case the
        # small scratch allocation deliberately lives until CK exits.
        if self.remote and not self.timed_out: K.VirtualFreeEx(self.process, self.remote, 0, 0x8000)
        K.CloseHandle(self.process)

    def guard(self, hwnd):
        pid = W.DWORD()
        U.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if not U.IsWindow(hwnd) or pid.value != self.pid:
            raise ValueError('Native window closed or belongs to a different process')

    def send(self, hwnd, message, wparam=0, lparam=0):
        self.guard(hwnd)
        result = C.c_size_t()
        if not U.SendMessageTimeoutW(hwnd, message, wparam, lparam, 2, 3000, C.byref(result)):
            self.timed_out = True
            raise TimeoutError('Native message was refused or timed out (Windows error ' + str(C.get_last_error()) + ')')
        return result.value

    def post(self, hwnd, message, wparam=0, lparam=0):
        self.guard(hwnd)
        if not U.PostMessageW(hwnd, message, wparam, lparam): raise OSError('Native command could not be queued')

    def put(self, value):
        size = C.sizeof(value)
        if size > 512: raise ValueError('Native structure exceeds scratch header')
        if not K.WriteProcessMemory(self.process, self.remote, C.byref(value), size, None): raise OSError('Cannot prepare native control message')
        return self.remote

    def text(self, hwnd):
        value = C.create_unicode_buffer(8192)
        size = self.send(hwnd, 13, len(value), C.addressof(value))
        if size >= len(value) - 1: raise ValueError('Native field exceeds snapshot limit')
        return value.value

    def set_text(self, hwnd, text):
        value = C.create_unicode_buffer(text)
        if not self.send(hwnd, 12, 0, C.addressof(value)) or self.text(hwnd) != text:
            raise ValueError('Native text field rejected the value')

    def find(self, title):
        matches = [h for h in windows() + windows(self.main) if caption(h) == title and U.IsWindowVisible(h)]
        matches = list(dict.fromkeys(matches))
        matches = [h for h in matches if self.same_process(h)]
        if len(matches) != 1: raise ValueError('Expected one visible native window: ' + title)
        return matches[0]

    def same_process(self, hwnd):
        pid = W.DWORD(); U.GetWindowThreadProcessId(hwnd, C.byref(pid))
        return pid.value == self.pid

    def control(self, parent, identity, cls=None):
        hwnd = U.GetDlgItem(parent, identity)
        self.guard(hwnd)
        if cls and classname(hwnd).lower() != cls.lower(): raise ValueError('Native control layout differs')
        return hwnd

    def row_text(self, hwnd, row, column=0, tab=False):
        self.guard(hwnd)
        item = TCITEM(mask=1, text=self.remote+512, textMax=4096) if tab else LVITEM(sub=column, text=self.remote+512, textMax=4096)
        self.send(hwnd, 0x133C if tab else 0x1073, row, self.put(item))
        value = C.create_unicode_buffer(4096)
        if not K.ReadProcessMemory(self.process, self.remote+512, value, C.sizeof(value), None): raise OSError('Cannot read native row')
        return value.value

    def rows(self, hwnd, columns=1):
        count = self.send(hwnd, 0x1004)
        if count > 10000: raise ValueError('Filter the native list before reading it')
        return [[self.row_text(hwnd, i, c) for c in range(columns)] for i in range(count)]

    def select(self, hwnd, row):
        if row < 0 or row >= self.send(hwnd, 0x1004): raise ValueError('Native row no longer exists')
        if self.send(hwnd, 0x102C, row, 3) == 3 and self.send(hwnd, 0x1032) == 1:
            return
        item = LVITEM(state=0, stateMask=3)
        self.send(hwnd, 0x102B, C.c_size_t(-1).value, self.put(item))
        item.state = 3
        self.send(hwnd, 0x102B, row, self.put(item))
        self.send(hwnd, 0x1013, row, 0)
        if self.send(hwnd, 0x102C, row, 3) != 3: raise ValueError('Native selection was rejected')

    def open_row(self, hwnd, row):
        self.select(hwnd, row)
        rect = W.RECT(0, 0, 0, 0)
        if not self.send(hwnd, 0x100E, row, self.put(rect)):
            raise ValueError('Native row has no visible rectangle')
        if not K.ReadProcessMemory(self.process, self.remote, C.byref(rect), C.sizeof(rect), None):
            raise OSError('Cannot read native row bounds')
        x, y = rect.left + 20, (rect.top + rect.bottom) // 2
        if not 0 <= x < 32768 or not 0 <= y < 32768: raise ValueError('Native row is outside the visible list')
        U.SetForegroundWindow(U.GetParent(hwnd))
        self.post(hwnd, 0x201, 1, (y << 16) | x)
        self.post(hwnd, 0x202, 0, (y << 16) | x)
        self.post(hwnd, 0x203, 1, (y << 16) | x)
        self.post(hwnd, 0x202, 0, (y << 16) | x)

    def menus(self, menu=None, prefix=''):
        result = []
        menu = menu or U.GetMenu(self.main)
        for index in range(max(0, U.GetMenuItemCount(menu))):
            text = C.create_unicode_buffer(256)
            U.GetMenuStringW(menu, index, text, len(text), 0x400)
            label = text.value.replace('&', '').split('\t')[0]
            child = U.GetSubMenu(menu, index)
            if child: result.extend(self.menus(child, prefix+label+'/'))
            elif label: result.append({'label': prefix+label, 'id': U.GetMenuItemID(menu, index)})
        return result

    def menu_command(self, name):
        matches = [m for m in self.menus() if m['label'].lower() == name.lower()]
        if len(matches) != 1: raise ValueError('Native menu unavailable: ' + name)
        self.post(self.main, 0x111, matches[0]['id'])

    def status(self):
        return {'pid': self.pid, 'title': caption(self.main), 'enabled': bool(U.IsWindowEnabled(self.main)),
                'windows': [{'title': caption(h), 'class': classname(h)} for h in windows() if self.same_process(h) and U.IsWindowVisible(h)],
                'active_plugin': caption(self.main).split(' - [', 1)[-1].split(']', 1)[0] if ' - [' in caption(self.main) else None}

    def quest(self, editor_id):
        candidates = []
        for hwnd in windows() + windows(self.main):
            if not self.same_process(hwnd) or not U.IsWindowVisible(hwnd): continue
            if classname(hwnd) == '#32770' and U.GetDlgItem(hwnd, 1777) and caption(hwnd) == 'Quest: ' + editor_id:
                candidates.append(hwnd)
        candidates = list(dict.fromkeys(candidates))
        if len(candidates) != 1: raise ValueError('Open exactly the named quest editor: ' + editor_id)
        root = candidates[0]
        if not U.IsWindowEnabled(root): raise ValueError('Finish the nested native dialog first')
        field = U.GetDlgItem(root, 5500)
        if field and self.text(field) != editor_id: raise ValueError('Native quest identity does not match')
        return root

    def open_quest(self, editor_id):
        if not U.IsWindowEnabled(self.main): raise ValueError('Finish the open native dialog first')
        opened = [h for h in windows() if self.same_process(h) and U.IsWindowVisible(h) and caption(h).startswith('Quest: ')]
        if opened:
            if len(opened) == 1 and caption(opened[0]) == 'Quest: ' + editor_id:
                self.quest(editor_id)
                return {'open': True, 'quest': editor_id}
            raise ValueError('Finish the open quest dialog before opening another quest')
        obj = self.find('Object Window')
        self.set_text(self.control(obj, 2581, 'Edit'), editor_id)
        listing = self.control(obj, 1041, 'SysListView32')
        rows = self.rows(listing)
        matches = [i for i, row in enumerate(rows) if row[0].rstrip('*') == editor_id]
        if len(matches) != 1: raise ValueError('Select Character > Quest in Object Window; the named quest must appear exactly once')
        self.open_row(listing, matches[0])
        return {'queued': True, 'quest': editor_id}

    def snapshot(self, editor_id):
        root = self.quest(editor_id)
        tab = self.control(root, 1777, 'SysTabControl32')
        count = self.send(tab, 0x1304)
        if count > 64: raise ValueError('Unexpected native quest tabs')
        pages = [self.row_text(tab, i, tab=True) for i in range(count)]
        controls = []
        for child in windows(root):
            if not U.IsWindowVisible(child): continue
            cls = classname(child)
            if cls not in ('Button', 'Edit', 'ComboBox', 'Static', 'SysListView32', 'SysTabControl32', '#32770'): continue
            item = {'id': U.GetDlgCtrlID(child), 'class': cls, 'text': self.text(child)}
            if cls == 'SysListView32': item['rows'] = self.rows(child, 3)
            if cls == 'Button': item['checked'] = self.send(child, 0xF0)
            controls.append(item)
        return {'quest': editor_id, 'title': caption(root), 'pages': pages, 'selected_page': pages[self.send(tab, 0x130B)], 'controls': controls}

    def page(self, editor_id, name):
        root = self.quest(editor_id)
        tab = self.control(root, 1777, 'SysTabControl32')
        pages = [self.row_text(tab, i, tab=True) for i in range(self.send(tab, 0x1304))]
        if name not in pages: raise ValueError('Native quest page not found')
        index = pages.index(name)
        if self.send(tab, 0x130B) != index:
            # TCM_SETCURFOCUS asks the control to select and notify its parent in
            # CK's own thread. WM_NOTIFY itself is not a cross-process protocol.
            self.post(tab, 0x1330, index)
        return {'queued': True, 'quest': editor_id, 'page': name}

    def accept(self, editor_id):
        root = self.quest(editor_id)
        self.post(root, 0x111, 1, self.control(root, 1, 'Button'))
        return {'queued': True, 'quest': editor_id}

    def compile_stage(self, editor_id, index):
        root = self.quest(editor_id)
        listing = self.control(root, 2172, 'SysListView32')
        rows = self.rows(listing)
        matches = [i for i, row in enumerate(rows) if row[0] == str(index)]
        if len(matches) != 1: raise ValueError('The stage is missing or ambiguous on Quest Stages')
        self.select(listing, matches[0])
        buttons = [h for h in windows(root) if U.IsWindowVisible(h) and U.GetDlgCtrlID(h) == 5465 and classname(h) == 'Button' and self.text(h) == 'Compile']
        if len(buttons) != 1: raise ValueError('Native stage Compile button is unavailable')
        self.quest(editor_id)
        self.post(buttons[0], 0xF5)
        return {'queued': True, 'quest': editor_id, 'stage': index, 'action': 'compile'}

    def save(self, plugin):
        if Path(plugin).name != plugin or not plugin.lower().endswith('.esp'): raise ValueError('Select an ESP basename')
        if not U.IsWindowEnabled(self.main): raise ValueError('Accept or cancel the quest editor before saving')
        if any(self.same_process(h) and U.IsWindowVisible(h) and caption(h).startswith('Quest: ') for h in windows()):
            raise ValueError('Accept or cancel open quest dialogs before saving')
        title = caption(self.main)
        if '[' + plugin + ']' not in title: raise ValueError('The expected plugin is not active in CK')
        self.menu_command('File/Save')
        return {'queued': True, 'plugin': plugin}

    def load(self, plugin, reload=False):
        if Path(plugin).name != plugin or not plugin.lower().endswith('.esp') or not (GAME / 'Data' / plugin).is_file():
            raise ValueError('Select an installed ESP basename')
        title = caption(self.main)
        active = '[' + plugin + ']' in title
        if active and not reload:
            return {'active': True, 'plugin': plugin}
        if '*' in title or ('[' in title.split('64-bit', 1)[-1] and not (active and reload)):
            raise ValueError('Save and finish the current plugin before automatic loading')
        if any(self.same_process(h) and U.IsWindowVisible(h) and caption(h).startswith('Quest: ') for h in windows()):
            raise ValueError('Accept or cancel open quest dialogs before reloading')
        dialogs = list(dict.fromkeys(h for h in windows() + windows(self.main) if self.same_process(h) and caption(h) == 'Data'))
        if not dialogs:
            if not U.IsWindowEnabled(self.main): raise ValueError('Wait for the native Data dialog to finish opening')
            self.menu_command('File/Data...')
            return {'queued': True, 'step': 'Opening Data; wait until it is visible, then repeat this command', 'plugin': plugin}
        if len(dialogs) != 1: raise ValueError('Finish duplicate Data dialogs before loading')
        dialog = dialogs[0]
        if not U.IsWindowVisible(dialog): raise ValueError('The Data dialog is still opening')
        search = U.GetDlgItem(dialog, 1003)
        if search: self.set_text(search, '')
        listing = self.control(dialog, 1056, 'SysListView32')
        matches = [i for i, row in enumerate(self.rows(listing)) if row[0].lower() == plugin.lower()]
        if len(matches) != 1: raise ValueError('Native plugin list has no unique requested plugin')
        self.select(listing, matches[0])
        # BM_CLICK depends on foreground activation; invoke this dialog's own
        # button command so background operation follows the same native handler.
        self.send(dialog, 0x111, 1121, self.control(dialog, 1121, 'Button'))
        status = self.row_text(listing, matches[0], 1)
        if 'active' not in status.lower(): raise ValueError('CK did not make the requested plugin active: ' + status)
        self.post(dialog, 0x111, 1, self.control(dialog, 1, 'Button'))
        return {'queued': True, 'active': True, 'plugin': plugin}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('status', 'load', 'reload', 'open', 'snapshot', 'page', 'compile', 'accept', 'save'))
    parser.add_argument('--plugin'); parser.add_argument('--quest'); parser.add_argument('--name'); parser.add_argument('--stage', type=int)
    args = parser.parse_args(argv)
    editor = None
    try:
        editor = Editor()
        if args.command in ('load', 'reload', 'save'):
            if not args.plugin: raise ValueError('--plugin is required')
            result = editor.load(args.plugin, reload=True) if args.command == 'reload' else getattr(editor, args.command)(args.plugin)
        elif args.command == 'status': result = editor.status()
        else:
            if not args.quest: raise ValueError('--quest is required')
            if args.command == 'compile':
                if args.stage is None: raise ValueError('--stage is required')
                result = editor.compile_stage(args.quest, args.stage)
            elif args.command == 'page':
                if not args.name: raise ValueError('--name is required')
                result = editor.page(args.quest, args.name)
            else: result = getattr(editor, 'open_quest' if args.command == 'open' else args.command)(args.quest)
        print(json.dumps({'ok': True, **result}, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}))
        return 1
    finally:
        if editor: editor.close()


if __name__ == '__main__': raise SystemExit(main())
