"""macOS-Anbindung: Berechtigungen, Tastenkuerzel, Text einfuegen, Menueleiste, Fenster-Feinschliff."""

import subprocess
import threading
import time

import re

import AppKit
import AVFoundation
import Foundation
import Quartz
from PyObjCTools import AppHelper

from app.i18n import tr
from app.paths import WEB

_MENUBAR_ICON = WEB / "menubar.png"


def _preload():
    """PyObjC laedt Funktionen und Konstanten erst beim ersten Zugriff. Greifen zwei Threads
    gleichzeitig zum ersten Mal auf denselben Namen zu, stuerzt einer mit KeyError ab.
    Darum hier einmal alle Namen aufloesen, die dieses Modul benutzt."""
    with open(__file__, encoding="utf-8") as f:
        src = f.read()
    mods = {"AppKit": AppKit, "AVFoundation": AVFoundation, "Foundation": Foundation, "Quartz": Quartz}
    for mod, name in set(re.findall(r"\b(AppKit|AVFoundation|Foundation|Quartz)\.(\w+)", src)):
        try:
            getattr(mods[mod], name)
        except Exception:
            pass  # z. B. NSGlassEffectView auf aelteren macOS-Versionen


_preload()

# ---------------------------------------------------------------------------- Berechtigungen
PRIVACY_URLS = {
    "camera": "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera",
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "input": "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
}


def camera_status():

    s = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(AVFoundation.AVMediaTypeVideo)
    return {0: "unknown", 1: "denied", 2: "denied", 3: "granted"}.get(s, "unknown")


def request_camera(done=lambda ok: None):

    AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
        AVFoundation.AVMediaTypeVideo, lambda ok: done(bool(ok)))


def accessibility_granted():
    return bool(Quartz.CGPreflightPostEventAccess())


def request_accessibility():
    Quartz.CGRequestPostEventAccess()


def input_monitoring_granted():
    return bool(Quartz.CGPreflightListenEventAccess())


def request_input_monitoring():
    Quartz.CGRequestListenEventAccess()


def open_privacy_settings(kind):
    subprocess.Popen(["open", PRIVACY_URLS[kind]])


# ---------------------------------------------------------------------------- Text einfuegen
def frontmost_app():
    """(Name der aktiven App, ist es diese App selbst?)"""
    import os
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return "", False
    return (app.localizedName() or ""), app.processIdentifier() == os.getpid()


def copy_text(text):
    pb = AppKit.NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, AppKit.NSPasteboardTypeString)


def insert_text(text):
    """Text an der Cursorposition der aktiven App einfuegen (ueber die Zwischenablage, wie Wispr Flow)."""
    pb = AppKit.NSPasteboard.generalPasteboard()
    old = pb.stringForType_(AppKit.NSPasteboardTypeString)
    pb.clearContents()
    pb.setString_forType_(text, AppKit.NSPasteboardTypeString)
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateCombinedSessionState)
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(src, 9, down)  # 9 = Taste V
        Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.01)

    def restore():
        time.sleep(0.6)
        if old is not None and pb.stringForType_(AppKit.NSPasteboardTypeString) == text:
            pb.clearContents()
            pb.setString_forType_(old, AppKit.NSPasteboardTypeString)
    threading.Thread(target=restore, daemon=True).start()


def play(name):
    snd = AppKit.NSSound.soundNamed_(name)
    if snd:
        snd.stop()
        snd.play()


# ---------------------------------------------------------------------------- Tastenkuerzel
KEYCODES = {"right_option": 61, "right_command": 54, "fn": 63}
FLAG_FOR = {
    "right_option": Quartz.kCGEventFlagMaskAlternate,
    "right_command": Quartz.kCGEventFlagMaskCommand,
    "fn": Quartz.kCGEventFlagMaskSecondaryFn,
}


class Hotkey:
    """Globale Taste: halten = sprechen; kurz tippen = freihaendig an/aus; Esc = abbrechen.

    Rueckrufe: on_press(), on_release(held_seconds), on_cancel(), on_escape()
    """

    TAP_SECONDS = 0.3

    def __init__(self, key, on_press, on_release, on_cancel, on_escape):
        self.key = key
        self.on_press, self.on_release, self.on_cancel, self.on_escape = on_press, on_release, on_cancel, on_escape
        self.down_at = None
        self.other_key = False
        self.tap = None
        self._cb = self._callback  # Referenz halten

    @property
    def active(self):
        return self.tap is not None

    def install(self):
        """Muss auf dem Main-Thread laufen. Gibt False zurueck, wenn die Berechtigung fehlt."""
        if self.tap is not None:
            return True
        mask = (Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged) | Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown))
        tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                      Quartz.kCGEventTapOptionListenOnly, mask, self._cb, None)
        if tap is None:
            return False
        src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetMain(), src, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        self.tap, self._src = tap, src
        return True

    def _callback(self, proxy, etype, event, refcon):
        try:
            if etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(self.tap, True)
                return event
            code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
            if etype == Quartz.kCGEventKeyDown:
                if code == 53:  # Esc
                    self._spawn(self.on_escape)
                if self.down_at is not None and not self.other_key:
                    self.other_key = True  # war ein Tastenkuerzel wie ⌥+E, kein Diktat
                    self._spawn(self.on_cancel)
                return event
            if code != KEYCODES.get(self.key):
                return event
            pressed = bool(Quartz.CGEventGetFlags(event) & FLAG_FOR[self.key])
            if pressed and self.down_at is None:
                self.down_at, self.other_key = time.time(), False
                self._spawn(self.on_press)
            elif not pressed and self.down_at is not None:
                held = time.time() - self.down_at
                self.down_at = None
                if not self.other_key:
                    self._spawn(self.on_release, held)
        except Exception as e:  # niemals den Event-Tap blockieren
            print("Hotkey-Fehler:", e)
        return event

    @staticmethod
    def _spawn(fn, *args):
        fn(*args)  # die Rueckrufe stellen nur in eine Warteschlange, blockieren also nicht


# ---------------------------------------------------------------------------- Menueleiste
class _MenuTarget(AppKit.NSObject):
    def initWithHandlers_(self, handlers):
        self = self.init()
        self.handlers = handlers
        return self

    def fire_(self, sender):
        fn = self.handlers.get(sender.representedObject())
        if fn:
            threading.Thread(target=fn, daemon=True).start()


class StatusItem:
    def __init__(self, handlers):
        """handlers: dict action -> callable (open, paste_last, toggle_llm, quit)."""
        self.target = _MenuTarget.alloc().initWithHandlers_(handlers)
        self.item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        self.menu = AppKit.NSMenu.alloc().init()
        self.menu.setAutoenablesItems_(False)
        self.labels = []               # (Menuepunkt, deutscher Text) fuer den Sprachwechsel
        self.status_line = self._add("Startet …", None)
        self.status_line.setEnabled_(False)
        self.hint_line = self._add("Rechte ⌥ halten und stumm sprechen", None)
        self.hint_line.setEnabled_(False)
        self.menu.addItem_(AppKit.NSMenuItem.separatorItem())
        self._add("Tacit öffnen …", "open", "o")
        self.paste_item = self._add("Letzten Text erneut einfügen", "paste_last")
        self.llm_item = self._add("KI-Korrektur", "toggle_llm")
        self.menu.addItem_(AppKit.NSMenuItem.separatorItem())
        self._add("Tacit beenden", "quit", "q")
        self.quit_items = []
        self.item.setMenu_(self.menu)
        self.set_state("idle")

    def take_over_quit(self):
        """⌘Q im App-Menue soll die App wirklich beenden (nicht nur das Fenster verstecken)."""
        def apply():
            main = AppKit.NSApplication.sharedApplication().mainMenu()
            if main is None or main.numberOfItems() == 0:
                return
            sub = main.itemAtIndex_(0).submenu()
            for i in range(sub.numberOfItems() if sub else 0):
                it = sub.itemAtIndex_(i)
                if it.keyEquivalent() == "q":
                    it.setTitle_(tr("Tacit beenden"))
                    self.quit_items.append(it)
                    it.setTarget_(self.target)
                    it.setAction_("fire:")
                    it.setRepresentedObject_("quit")
        AppHelper.callAfter(apply)

    def _add(self, title, action, key=""):
        it = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(tr(title), "fire:" if action else None, key)
        if action:
            self.labels.append((it, title))
        it.setTarget_(self.target)
        it.setRepresentedObject_(action)
        self.menu.addItem_(it)
        return it

    def relabel(self, hint=None):
        """Nach einem Sprachwechsel alle Menuetexte neu setzen."""
        def apply():
            for it, title in self.labels:
                it.setTitle_(tr(title))
            for it in self.quit_items:
                it.setTitle_(tr("Tacit beenden"))
            self.hint_line.setTitle_(hint or tr("Rechte ⌥ halten und stumm sprechen"))
        AppHelper.callAfter(apply)

    def set_state(self, state, status=None, llm=None, has_last=None):
        def apply():
            if state in ("idle", None) and _MENUBAR_ICON.exists():
                img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(_MENUBAR_ICON))
                if img is not None:
                    img.setSize_((22, 18))  # Datei ist @2x
            else:
                symbol = {"recording": "mouth.fill", "processing": "ellipsis.circle", "loading": "hourglass"}.get(state, "mouth")
                img = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, "Tacit")
            if img is not None:
                img.setTemplate_(True)
                self.item.button().setImage_(img)
            else:
                self.item.button().setTitle_("👄")
            if status:
                self.status_line.setTitle_(status)
            if llm is not None:
                self.llm_item.setState_(AppKit.NSControlStateValueOn if llm else AppKit.NSControlStateValueOff)
            if has_last is not None:
                self.paste_item.setEnabled_(bool(has_last))
        AppHelper.callAfter(apply)


# ---------------------------------------------------------------------------- Fenster & App
def set_app_identity(name, icon_path=None):
    bundle = Foundation.NSBundle.mainBundle()
    info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
    if info is not None:
        info["CFBundleName"] = name
    if icon_path:
        img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(icon_path))
        if img:
            AppKit.NSApplication.sharedApplication().setApplicationIconImage_(img)


def set_dock_visible(visible):
    def apply():
        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular if visible
                                 else AppKit.NSApplicationActivationPolicyAccessory)
        if visible:
            app.activateIgnoringOtherApps_(True)
    AppHelper.callAfter(apply)


def style_main_window(nswindow):
    """Fenster ohne sichtbare Titelleiste, aber mit den normalen Ampel-Knoepfen (wie Systemeinstellungen)."""
    def apply():
        for b in (AppKit.NSWindowCloseButton, AppKit.NSWindowMiniaturizeButton, AppKit.NSWindowZoomButton):
            btn = nswindow.standardWindowButton_(b)
            if btn:
                btn.setHidden_(False)
        nswindow.setStyleMask_(nswindow.styleMask() | AppKit.NSWindowStyleMaskResizable)
        nswindow.setMovableByWindowBackground_(False)
    AppHelper.callAfter(apply)


SIDEBAR_WIDTH = 218   # muss zu .sidebar in app.css passen
SIDEBAR_INSET = 8


def glass_available():
    """Liquid Glass (macOS 26+) – NSGlassEffectView gibt es nur auf neuen Systemen."""
    import objc
    try:
        objc.lookUpClass("NSGlassEffectView")
        return True
    except objc.nosuchclass_error:
        return False


def style_vibrancy(nswindow, glass=False):
    """Fenster-Material wie in nativen Apps. Mit glass=True schwebt die Seitenleiste als
    Liquid-Glass-Flaeche ueber dem Fensterhintergrund (wie im Finder ab macOS 26)."""
    def apply():
        nswindow.setHasShadow_(True)
        effect = None
        stack = [nswindow.contentView()]
        while stack:
            v = stack.pop()
            if isinstance(v, AppKit.NSVisualEffectView):
                v.setMaterial_(AppKit.NSVisualEffectMaterialSidebar)
                v.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
                v.setState_(AppKit.NSVisualEffectStateFollowsWindowActiveState)
                effect = v
            stack.extend(v.subviews() or [])
        if glass and effect is not None:
            import objc
            Glass = objc.lookUpClass("NSGlassEffectView")
            host = effect.superview()
            h = host.frame().size.height
            g = Glass.alloc().initWithFrame_(AppKit.NSMakeRect(
                SIDEBAR_INSET, SIDEBAR_INSET, SIDEBAR_WIDTH - SIDEBAR_INSET, h - 2 * SIDEBAR_INSET))
            g.setAutoresizingMask_(AppKit.NSViewHeightSizable | AppKit.NSViewMaxXMargin)
            if g.respondsToSelector_("setCornerRadius:"):
                g.setCornerRadius_(18.0)
            # zwischen Fensterhintergrund und Webinhalt einsetzen
            host.addSubview_positioned_relativeTo_(g, AppKit.NSWindowAbove, effect)
            _keep.append(g)
        nswindow.invalidateShadow()
    AppHelper.callAfter(apply)


_keep = []


def show_main_window(nswindow):
    def apply():
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        nswindow.makeKeyAndOrderFront_(None)
    AppHelper.callAfter(apply)


def hide_window(nswindow):
    AppHelper.callAfter(nswindow.orderOut_, None)


def window_visible(nswindow):
    return bool(nswindow.isVisible())


def window_key(nswindow):
    return bool(nswindow.isKeyWindow())


def setup_overlay(nswindow, width, height):
    def apply():
        nswindow.setLevel_(AppKit.NSStatusWindowLevel)
        nswindow.setIgnoresMouseEvents_(True)
        nswindow.setHasShadow_(False)
        nswindow.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary)
        place_overlay(nswindow, width, height)
    AppHelper.callAfter(apply)


def place_overlay(nswindow, width, height):
    screen = AppKit.NSScreen.mainScreen()
    vf = screen.visibleFrame()
    x = vf.origin.x + (vf.size.width - width) / 2
    y = vf.origin.y + 28
    nswindow.setFrame_display_(AppKit.NSMakeRect(x, y, width, height), True)


def show_overlay(nswindow, width, height):
    def apply():
        place_overlay(nswindow, width, height)
        nswindow.orderFrontRegardless()  # ohne der aktiven App den Fokus zu nehmen
    AppHelper.callAfter(apply)
