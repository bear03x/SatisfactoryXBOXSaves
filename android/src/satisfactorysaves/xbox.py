"""Gets Satisfactory cloud saves from Xbox, using ardax12's xbox_save_harvest package.

That package (MIT licence, bundled in src/xbox_save_harvest) does all the talking to
Microsoft and Xbox; this file only decides what to ask it for. Everything is read-only.
"""
import os
import shutil
import time
from pathlib import Path

import httpx

from satisfactorysaves.blueprints import find_blueprints
from satisfactorysaves.savelib import find_saves


class NoSavesError(RuntimeError):
    pass


class PatientTransport(httpx.BaseTransport):
    """Waits and tries again when the phone has no connection for a while.

    Android can cut an app's network access while it sits in the background, for example
    while you are signing in on microsoft.com/link. Requests that fail to connect never
    reached the server, so it is safe to simply try them again once the app is back.
    """

    def __init__(self, inner=None, patience=240.0, pause=3.0, on_wait=None):
        self.inner = inner or httpx.HTTPTransport()
        self.patience = patience
        self.pause = pause
        self.on_wait = on_wait

    def handle_request(self, request):
        deadline = time.monotonic() + self.patience
        told = False
        while True:
            try:
                return self.inner.handle_request(request)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if time.monotonic() >= deadline:
                    raise
                if self.on_wait and not told:
                    told = True
                    self.on_wait("No connection right now. Waiting for it to come back...")
                time.sleep(self.pause)

    def close(self):
        self.inner.close()


def fetch_satisfactory_saves(data_dir, export_dir, on_code, on_status):
    """Sign in (or reuse the saved sign-in) and download everything.

    Returns (saves newest first, blueprints, blueprint problem text).

    Runs in a background thread. on_code(prompt) is called when the person has to enter
    a code at microsoft.com/link; on_status(text) is called with progress messages.
    """
    # The downloader keeps its sign-in under %LOCALAPPDATA%; point that at the app's private folder.
    os.environ["LOCALAPPDATA"] = str(data_dir)

    from xbox_save_harvest.auth import authenticate_session
    from xbox_save_harvest.discovery.titlehub import fetch_title_history, find_matching_titles
    from xbox_save_harvest.export.archive import export_title_raw
    from xbox_save_harvest.export.reconstruct import reconstruct_from_raw

    export_dir = Path(export_dir)
    shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True, exist_ok=True)

    transport = PatientTransport(on_wait=on_status)
    with httpx.Client(timeout=60.0, transport=transport) as client:
        on_status("Signing in...")
        session = authenticate_session(client=client, on_device_code=on_code)
        xuid = session.xuid or ""

        on_status("Looking for Satisfactory in your Xbox library...")
        history = fetch_title_history(client, xuid=xuid, xsts_token=session.xsts_token)
        titles = [t for t in find_matching_titles(history.titles, ["satisfactory"]) if t.service_config_id]
        if not titles:
            raise NoSavesError("Satisfactory was not found in your Xbox game history for this account.")

        for title in titles:
            on_status("Downloading saves for %s..." % title.name)
            result = export_title_raw(client, xuid=xuid, xsts_token=session.xsts_token,
                                      title=title, output_root=export_dir, on_progress=on_status)
            if result.status == "empty":
                continue
            reconstruct_from_raw(result.output_dir)

    saves = find_saves(export_dir)
    blueprints, problem = find_blueprints(export_dir)
    if not saves and not blueprints:
        raise NoSavesError("No synced Satisfactory saves were found. On your Xbox, save the game, "
                           "return to Home and wait a minute, then try again.")
    return saves, blueprints, problem


def sign_out(data_dir):
    """Forget the saved sign-in so the next run asks for a new code."""
    session = Path(data_dir) / "PcGamepassSaveHarvest" / "session.json"
    try:
        session.unlink()
        return True
    except FileNotFoundError:
        return False
