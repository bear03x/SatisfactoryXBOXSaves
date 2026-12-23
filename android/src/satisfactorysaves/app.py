"""Satisfactory Saves for Android.

Signs in to Xbox, downloads your Satisfactory cloud saves, lets you pick one and
saves it as a .sav file in your phone's Downloads folder, ready to upload to
Satisfactory save readers. Single blueprints can be saved as .sbp files. Read-only: nothing is changed in your Xbox account.
"""
import asyncio
import traceback

import toga
from toga.style import Pack
from toga.style.pack import CENTER, COLUMN, ROW

from satisfactorysaves import android_io, blueprints, savelib, xbox

# FICSIT orange and dark grey, like the game's own menus.
ORANGE = "#F99D1C"
BG = "#1F2226"      # app background
PANEL = "#2C3036"   # boxes and the save list
TEXT = "#ECE9E4"
MUTED = "#9AA0A6"
LINE = 38           # characters per line: Android labels don't wrap, so text is cut into lines
SMALL_LINE = 46

LINK_URL = "https://www.microsoft.com/link"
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
        self.blueprints = []
        self.world_bps = {}
        self.busy = False
        self.code = ""

        title = label("Satisfactory saves", wrap_at=None, font_size=24, font_weight="bold",
                      color=ORANGE, margin_bottom=6)
        intro = label("Downloads your Satisfactory saves (.sav) and blueprints (.sbp) from Xbox "
                      "cloud storage. First save in the game on your "
                      "Xbox, go back to the Home screen and wait a minute so it syncs.",
                      margin_bottom=12)
        self.get_btn = button("Get my files from Xbox", self.get_saves, margin_bottom=8)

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
        self.indicator_slot = toga.Box(style=Pack(direction=COLUMN))
        self.status = label("Ready.", margin_bottom=12)

        self.picker = toga.Selection(items=[], on_change=self.picked,
                                     style=Pack(margin_bottom=4, background_color=PANEL))
        self.picked_info = label("", color=MUTED, font_size=13, margin_bottom=8)
        self.save_btn = button("Save to Downloads", self.save_selected, margin_bottom=8)
        self.save_btn.enabled = False
        self.picker_slot = toga.Box(style=Pack(direction=COLUMN))
        self.picker_box = toga.Box(style=Pack(direction=COLUMN), children=[
            label("Choose a save:", margin_bottom=4),
            self.picker, self.picked_info, self.save_btn,
            button("Open saves folder", self.open_save_folder, margin_bottom=8),
        ])

        # Saves and Blueprints are two pages; only one is on screen at a time.
        self.world_picker = toga.Selection(items=[], on_change=self.world_picked,
                                           style=Pack(margin_bottom=8, background_color=PANEL))
        self.bp_picker = toga.Selection(items=[], on_change=self.bp_picked,
                                        style=Pack(margin_bottom=4, background_color=PANEL))
        self.bp_info = label("", color=MUTED, font_size=13, margin_bottom=8)
        self.bp_btn = button("Save blueprint to Downloads", self.save_blueprint, margin_bottom=8)
        self.bp_btn.enabled = False
        self.bp_box = toga.Box(style=Pack(direction=COLUMN), children=[
            label("Choose a world:", margin_bottom=4), self.world_picker,
            label("Choose a blueprint:", margin_bottom=4), self.bp_picker,
            self.bp_info, self.bp_btn,
            button("Open blueprints folder", self.open_bp_folder, margin_bottom=8),
        ])
        self.save_tab = button("Saves", self.show_save_page, flex=1, margin_right=6)
        self.bp_tab = button("Blueprints", self.show_bp_page, flex=1)
        self.tab_row = toga.Box(style=Pack(direction=ROW, margin_bottom=10),
                                children=[self.save_tab, self.bp_tab])
        self.tab_slot = toga.Box(style=Pack(direction=COLUMN))

        sign_out = button("Sign out of Xbox on this phone", self.sign_out, margin_bottom=12)
        self.log = toga.MultilineTextInput(readonly=True, value="",
                                           style=Pack(height=170, margin_bottom=8,
                                                      background_color=PANEL, color=TEXT))
        footer = label("Uses ardax12's xbox-cloud-save-downloader (MIT). Read-only. Nothing is "
                       "uploaded anywhere by this app. Not affiliated with Coffee Stain Studios "
                       "or Microsoft.", wrap_at=SMALL_LINE, font_size=11, color=MUTED)

        main = toga.Box(style=Pack(direction=COLUMN, margin=16, background_color=BG), children=[
            title, intro, self.get_btn, self.code_slot, self.indicator_slot, self.status,
            self.tab_slot, self.picker_slot, sign_out, label("Details:", color=MUTED, margin_bottom=4),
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
        self.bp_btn.enabled = (not busy) and bool(self.world_bps)
        if busy:
            if self.indicator not in self.indicator_slot.children:
                self.indicator_slot.add(self.indicator)
            self.indicator.start()
        else:
            self.indicator.stop()
            self.indicator_slot.clear()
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
        self.blueprints = []
        self.world_bps = {}
        self.picker.items = []
        self.world_picker.items = []
        self.bp_picker.items = []
        self.picker_slot.clear()
        self.tab_slot.clear()
        self.set_busy(True, "Signing in to Xbox...")
        try:
            data_dir = self.paths.data
            data_dir.mkdir(parents=True, exist_ok=True)
            saves, bps, problem = await asyncio.to_thread(
                xbox.fetch_satisfactory_saves, data_dir, self.paths.cache / "export",
                self._code_from_thread, self._status_from_thread)
            self.show_results(saves, bps, problem)
        except xbox.NoSavesError as e:
            self.say(str(e))
        except Exception as e:  # network, sign-in or Xbox problems
            self.say("That didn't work. See the details below.")
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
            self.hide_code()
            self.set_busy(False)

    def show_results(self, saves, bps, problem):
        if saves:
            self.show_saves(saves)
            self.mark_tab(self.save_tab)
        self.load_blueprints(bps)
        self.tab_slot.add(self.tab_row)
        if not saves:
            self.show_bp_page(None)
        self.say("Found %d saves and %d blueprints." % (len(saves), len(bps)))
        if problem:
            self.append_log("Blueprints could not be read: " + problem)

    def load_blueprints(self, bps):
        self.blueprints = bps
        worlds = []
        for b in bps:
            if b["world"] not in worlds:
                worlds.append(b["world"])
        self.world_picker.items = worlds
        if worlds:
            self.world_picker.value = worlds[0]
            self.world_picked(self.world_picker)

    def world_picked(self, widget, **kwargs):
        self.world_bps = {}
        for b in self.blueprints:
            if b["world"] != self.world_picker.value:
                continue
            text = b["name"] if len(b["name"]) <= 30 else b["name"][:29] + "\u2026"
            n, key = 2, text
            while key in self.world_bps:
                key, n = "%s (%d)" % (text, n), n + 1
            self.world_bps[key] = b
        self.bp_picker.items = list(self.world_bps)
        if self.world_bps:
            self.bp_picker.value = next(iter(self.world_bps))
        self.bp_picked(self.bp_picker)
        self.bp_btn.enabled = (not self.busy) and bool(self.world_bps)

    def bp_picked(self, widget, **kwargs):
        b = self.world_bps.get(self.bp_picker.value) if self.bp_picker.value else None
        text = "%s\n%s" % (b["name"], " ".join(b["desc"].split())[:200] or "No description") if b else ""
        self.bp_info.text = savelib.wrap(text, LINE) if b else ""

    def mark_tab(self, tab):
        """Orange for the page you are on, grey for the other one."""
        for t in (self.save_tab, self.bp_tab):
            t.style.background_color = ORANGE if t is tab else PANEL
            t.style.color = BG if t is tab else TEXT

    def show_page(self, box):
        self.mark_tab(self.save_tab if box is self.picker_box else self.bp_tab)
        if box not in self.picker_slot.children:
            self.picker_slot.clear()
            self.picker_slot.add(box)

    async def show_save_page(self, widget):
        if self.saves:
            self.show_page(self.picker_box)
        else:
            self.mark_tab(self.save_tab)
            self.picker_slot.clear()
            self.say("No saves were found.")

    def show_bp_page(self, widget):
        if self.blueprints:
            self.show_page(self.bp_box)
        else:
            self.mark_tab(self.bp_tab)
            self.picker_slot.clear()
            self.say("No blueprints were found. Make one in the game, then try again.")

    async def save_blueprint(self, widget):
        bp = self.world_bps.get(self.bp_picker.value)
        if not bp or self.busy:
            return
        self.set_busy(True, "Saving...")
        try:
            folder = self.paths.cache / "blueprint"
            folder.mkdir(parents=True, exist_ok=True)
            for name, data in blueprints.files(bp):
                (folder / name).write_bytes(data)
                await asyncio.to_thread(android_io.save_to_downloads, folder / name, name,
                                        "Satisfactory/Blueprints")
                (folder / name).unlink()
            self.say("Saved %s (.sbp and .sbpcfg) in Downloads/Satisfactory/Blueprints." % bp["name"])
        except Exception as e:
            self.say("Could not save the blueprint. See the details below.")
            self.append_log("%s: %s" % (type(e).__name__, e))
            self.append_log(traceback.format_exc()[-1500:])
        finally:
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

    def open_folder(self, folder):
        try:
            android_io.open_downloads_folder(folder)
        except Exception as e:
            self.say("Couldn't open the folder. In your phone's files app, look in "
                     "Downloads/%s." % folder)
            self.append_log("%s: %s" % (type(e).__name__, e))

    async def open_save_folder(self, widget):
        self.open_folder("Satisfactory")

    async def open_bp_folder(self, widget):
        self.open_folder("Satisfactory/Blueprints")

    async def open_link(self, widget):
        android_io.open_url(LINK_URL)

    async def copy_code(self, widget):
        android_io.copy_text("Xbox sign-in code", self.code)
        self.say("Code copied.")

    async def sign_out(self, widget):
        gone = xbox.sign_out(self.paths.data)
        self.say("Signed out." if gone else "You weren't signed in.")


def main():
    return SatisfactorySaves()
