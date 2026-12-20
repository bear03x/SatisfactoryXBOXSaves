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

LINK_URL = "https://www.microsoft.com/link"
CALCULATOR_URL = "https://satisfactory-calculator.com/en/interactive-map"
LOG_LIMIT = 6000


class SatisfactorySaves(toga.App):
    def startup(self):
        self.saves = {}
        self.busy = False
        self.code = ""

        title = toga.Label("Satisfactory saves", style=Pack(font_size=24, font_weight="bold", margin_bottom=6))
        intro = toga.Label(
            "Gets your Satisfactory saves from Xbox cloud storage and saves them as .sav files "
            "for Satisfactory save readers. First save in the game on your Xbox, go back to the "
            "Home screen and wait a minute so it syncs.",
            style=Pack(margin_bottom=12),
        )
        self.get_btn = toga.Button("Get my saves from Xbox", on_press=self.get_saves,
                                   style=Pack(margin_bottom=8))

        # Shown only while you need to enter the sign-in code.
        self.code_slot = toga.Box(style=Pack(direction=COLUMN))
        self.code_label = toga.Label("", style=Pack(font_size=34, font_weight="bold",
                                                    text_align=CENTER, margin=8))
        self.code_box = toga.Box(style=Pack(direction=COLUMN, margin_bottom=8), children=[
            toga.Label("Open microsoft.com/link and enter this code, then sign in with the "
                       "account you play on:", style=Pack(margin_bottom=4)),
            self.code_label,
            toga.Box(style=Pack(direction=ROW), children=[
                toga.Button("Open microsoft.com/link", on_press=self.open_link,
                            style=Pack(flex=1, margin_right=6)),
                toga.Button("Copy code", on_press=self.copy_code, style=Pack(flex=1)),
            ]),
        ])

        self.indicator = toga.ActivityIndicator(style=Pack(margin_bottom=4))
        self.status = toga.Label("Ready.", style=Pack(margin_bottom=12))

        self.picker = toga.Selection(items=[], style=Pack(margin_bottom=8))
        self.save_btn = toga.Button("Save to Downloads", on_press=self.save_selected,
                                    enabled=False, style=Pack(margin_bottom=8))
        self.calc_btn = toga.Button("Open Satisfactory Calculator", on_press=self.open_calculator,
                                    style=Pack(margin_bottom=16))
        self.picker_box = toga.Box(style=Pack(direction=COLUMN), children=[
            toga.Label("Choose a save:", style=Pack(margin_bottom=4)),
            self.picker, self.save_btn, self.calc_btn,
        ])

        sign_out = toga.Button("Sign out of Xbox on this phone", on_press=self.sign_out,
                               style=Pack(margin_bottom=12))
        self.log = toga.MultilineTextInput(readonly=True, value="",
                                           style=Pack(height=170, margin_bottom=8))
        footer = toga.Label(
            "Uses ardax12's xbox-cloud-save-downloader (MIT). Read-only. Nothing is uploaded "
            "anywhere by this app. Not affiliated with Coffee Stain Studios or Microsoft.",
            style=Pack(font_size=11))

        main = toga.Box(style=Pack(direction=COLUMN, margin=16), children=[
            title, intro, self.get_btn, self.code_slot, self.indicator, self.status,
            self.picker_box, sign_out, toga.Label("Details:", style=Pack(margin_bottom=4)),
            self.log, footer,
        ])
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.main_window.content = toga.ScrollContainer(content=main, horizontal=False)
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
            self.status.text = text

    def append_log(self, line):
        text = (self.log.value + line + "\n")[-LOG_LIMIT:]
        self.log.value = text

    def show_code(self, code):
        self.code = code
        self.code_label.text = code
        if self.code_box not in self.code_slot.children:
            self.code_slot.add(self.code_box)
        self.status.text = "Waiting for you to sign in..."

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
        self.set_busy(True, "Signing in to Xbox...")
        try:
            data_dir = self.paths.data
            data_dir.mkdir(parents=True, exist_ok=True)
            saves = await asyncio.to_thread(
                xbox.fetch_satisfactory_saves, data_dir, self.paths.cache / "export",
                self._code_from_thread, self._status_from_thread)
            self.show_saves(saves)
        except xbox.NoSavesError as e:
            self.status.text = str(e)
        except Exception as e:  # network, sign-in or Xbox problems
            self.status.text = "That didn't work. See the details below."
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
            self.hide_code()
            self.set_busy(False)

    def show_saves(self, saves):
        labels, seen = [], {}
        for s in saves:
            label = savelib.describe(s)
            seen[label] = seen.get(label, 0) + 1
            if seen[label] > 1:
                label = "%s (%d)" % (label, seen[label])
            labels.append(label)
            self.saves[label] = s
        self.picker.items = labels
        self.picker.value = labels[0]
        self.status.text = "Found %d saves. The newest is selected." % len(labels)

    async def save_selected(self, widget):
        save = self.saves.get(self.picker.value)
        if not save or self.busy:
            return
        self.set_busy(True, "Saving...")
        try:
            name = savelib.safe_filename(save["name"])
            await asyncio.to_thread(android_io.save_to_downloads, save["path"], name)
            self.status.text = "Saved %s in Downloads/Satisfactory." % name
        except Exception as e:
            self.status.text = "Could not save the file. See the details below."
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
            self.set_busy(False)

    async def open_link(self, widget):
        android_io.open_url(LINK_URL)

    async def copy_code(self, widget):
        android_io.copy_text("Xbox sign-in code", self.code)
        self.status.text = "Code copied."

    async def open_calculator(self, widget):
        android_io.open_url(CALCULATOR_URL)

    async def sign_out(self, widget):
        gone = xbox.sign_out(self.paths.data)
        self.status.text = "Signed out." if gone else "You weren't signed in."


def main():
    return SatisfactorySaves()
