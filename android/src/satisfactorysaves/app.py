"""Satisfactory Saves for Android.

Signs in to Xbox, downloads your Satisfactory cloud saves, lets you pick one and
saves it as a .sav file in your phone's Downloads folder, ready to upload to
Satisfactory save readers. Read-only: nothing is changed in your Xbox account.
"""
import asyncio
import traceback

import toga
from toga.style import Pack
from toga.style.pack import CENTER, COLUMN, ROW

from satisfactorysaves import android_io, savelib, xbox

# FICSIT orange and dark grey, like the game's own menus.
ORANGE = "#F99D1C"
BG = "#1F2226"      # app background
PANEL = "#2C3036"   # boxes and the save list
TEXT = "#ECE9E4"
MUTED = "#9AA0A6"
LINE = 38           # characters per line: Android labels don't wrap, so text is cut into lines
SMALL_LINE = 46

LINK_URL = "https://www.microsoft.com/link"
CALCULATOR_URL = "https://satisfactory-calculator.com/en/interactive-map"
LOG_LIMIT = 6000


def label(text, wrap_at=LINE, **style):
    style.setdefault("color", TEXT)
    return toga.Label(savelib.wrap(text, wrap_at) if wrap_at else text, style=Pack(**style))


def button(text, on_press, **style):
    return toga.Button(text, on_press=on_press,
                       style=Pack(background_color=ORANGE, color=BG, font_weight="bold", **style))


class SatisfactorySaves(toga.App):
    def startup(self):
        self.saves = {}
        self.busy = False
        self.code = ""

        title = label("Satisfactory saves", wrap_at=None, font_size=24, font_weight="bold",
                      color=ORANGE, margin_bottom=6)
        intro = label("Gets your Satisfactory saves from Xbox cloud storage and saves them as "
                      ".sav files for Satisfactory save readers. First save in the game on your "
                      "Xbox, go back to the Home screen and wait a minute so it syncs.",
                      margin_bottom=12)
        self.get_btn = button("Get my saves from Xbox", self.get_saves, margin_bottom=8)

        # Shown only while you need to enter the sign-in code.
        self.code_slot = toga.Box(style=Pack(direction=COLUMN))
        self.code_label = label("", wrap_at=None, font_size=34, font_weight="bold", color=ORANGE,
                                text_align=CENTER, margin=8)
        self.code_box = toga.Box(style=Pack(direction=COLUMN, margin_bottom=8, margin=8,
                                            background_color=PANEL), children=[
            label("Open microsoft.com/link and enter this code, then sign in with the "
                  "account you play on:", margin_bottom=4),
            self.code_label,
            toga.Box(style=Pack(direction=ROW), children=[
                button("Open link", self.open_link, flex=1, margin_right=6),
                button("Copy code", self.copy_code, flex=1),
            ]),
        ])

        self.indicator = toga.ActivityIndicator(style=Pack(margin_bottom=4))
        self.status = label("Ready.", margin_bottom=12)

        self.picker = toga.Selection(items=[], on_change=self.picked,
                                     style=Pack(margin_bottom=4, background_color=PANEL))
        self.picked_info = label("", color=MUTED, font_size=13, margin_bottom=8)
        self.save_btn = button("Save to Downloads", self.save_selected, margin_bottom=8)
        self.save_btn.enabled = False
        self.calc_btn = button("Open Satisfactory Calculator", self.open_calculator,
                               margin_bottom=16)
        self.picker_slot = toga.Box(style=Pack(direction=COLUMN))
        self.picker_box = toga.Box(style=Pack(direction=COLUMN), children=[
            label("Choose a save:", margin_bottom=4),
            self.picker, self.picked_info, self.save_btn, self.calc_btn,
        ])

        sign_out = button("Sign out of Xbox on this phone", self.sign_out, margin_bottom=12)
        self.log = toga.MultilineTextInput(readonly=True, value="",
                                           style=Pack(height=170, margin_bottom=8,
                                                      background_color=PANEL, color=TEXT))
        footer = label("Uses ardax12's xbox-cloud-save-downloader (MIT). Read-only. Nothing is "
                       "uploaded anywhere by this app. Not affiliated with Coffee Stain Studios "
                       "or Microsoft.", wrap_at=SMALL_LINE, font_size=11, color=MUTED)

        main = toga.Box(style=Pack(direction=COLUMN, margin=16, background_color=BG), children=[
            title, intro, self.get_btn, self.code_slot, self.indicator, self.status,
            self.picker_slot, sign_out, label("Details:", color=MUTED, margin_bottom=4),
            self.log, footer,
        ])
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.main_window.content = toga.ScrollContainer(content=main, horizontal=False,
                                                     style=Pack(background_color=BG))
        self.main_window.show()

    # ----- small helpers (all run on the screen's own thread) -----

    def set_busy(self, busy, text=None):
        self.busy = busy
        self.get_btn.enabled = not busy
        self.save_btn.enabled = (not busy) and bool(self.saves)
        if busy:
            self.indicator.start()
        else:
            self.indicator.stop()
        if text is not None:
            self.say(text)

    def say(self, text):
        self.status.text = savelib.wrap(text, LINE)

    def picked(self, widget, **kwargs):
        save = self.saves.get(self.picker.value) if self.picker.value else None
        self.picked_info.text = savelib.wrap(savelib.details(save), LINE) if save else ""

    def append_log(self, line):
        text = (self.log.value + line + "\n")[-LOG_LIMIT:]
        self.log.value = text

    def show_code(self, code):
        self.code = code
        self.code_label.text = code
        if self.code_box not in self.code_slot.children:
            self.code_slot.add(self.code_box)
        self.say("Waiting for you to sign in...")

    def hide_code(self):
        if self.code_box in self.code_slot.children:
            self.code_slot.remove(self.code_box)

    # ----- called from the background thread -----

    def _code_from_thread(self, prompt):
        self.loop.call_soon_threadsafe(self.show_code, prompt.user_code)

    def _status_from_thread(self, message):
        self.loop.call_soon_threadsafe(self.append_log, str(message))

    # ----- buttons -----

    async def get_saves(self, widget):
        if self.busy:
            return
        self.log.value = ""
        self.saves = {}
        self.picker.items = []
        if self.picker_box in self.picker_slot.children:
            self.picker_slot.remove(self.picker_box)
        self.set_busy(True, "Signing in to Xbox...")
        try:
            data_dir = self.paths.data
            data_dir.mkdir(parents=True, exist_ok=True)
            saves = await asyncio.to_thread(
                xbox.fetch_satisfactory_saves, data_dir, self.paths.cache / "export",
                self._code_from_thread, self._status_from_thread)
            self.show_saves(saves)
        except xbox.NoSavesError as e:
            self.say(str(e))
        except Exception as e:  # network, sign-in or Xbox problems
            self.say("That didn't work. See the details below.")
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
            self.hide_code()
            self.set_busy(False)

    def show_saves(self, saves):
        labels, seen = [], {}
        for s in saves:
            text = savelib.short_label(s)
            seen[text] = seen.get(text, 0) + 1
            if seen[text] > 1:
                text = "%s (%d)" % (text, seen[text])
            labels.append(text)
            self.saves[text] = s
        if self.picker_box not in self.picker_slot.children:
            self.picker_slot.add(self.picker_box)
        self.picker.items = labels
        self.picker.value = labels[0]
        self.picked(self.picker)
        self.say("Found %d saves. The newest is selected." % len(labels))

    async def save_selected(self, widget):
        save = self.saves.get(self.picker.value)
        if not save or self.busy:
            return
        self.set_busy(True, "Saving...")
        try:
            name = savelib.safe_filename(save["name"])
            await asyncio.to_thread(android_io.save_to_downloads, save["path"], name)
            self.say("Saved %s in Downloads/Satisfactory." % name)
        except Exception as e:
            self.say("Could not save the file. See the details below.")
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
            self.set_busy(False)

    async def open_link(self, widget):
        android_io.open_url(LINK_URL)

    async def copy_code(self, widget):
        android_io.copy_text("Xbox sign-in code", self.code)
        self.say("Code copied.")

    async def open_calculator(self, widget):
        android_io.open_url(CALCULATOR_URL)

    async def sign_out(self, widget):
        gone = xbox.sign_out(self.paths.data)
        self.say("Signed out." if gone else "You weren't signed in.")


def main():
    return SatisfactorySaves()
