# Satisfactory Xbox Save Manager

Satisfactory on Xbox keeps its saves in Microsoft's cloud, in a format save readers can't open directly.
This Windows app shows your cloud saves with their real names, and has three tabs:

- **Home:** what the app does and how to get started.
- **Download:** copies saves (`.sav`) and single blueprints (`.sbp` and `.sbpcfg`) to your PC. Changes nothing.
- **Upload (experimental):** replaces a cloud save with a `.sav`, or adds blueprints to one of your worlds. Pick `.sbp`
  files, or a `.zip` to add every blueprint inside it.

> **Uploading is at your own risk.** It can corrupt or lose saves, and it likely breaks the Microsoft Services
> Agreement, so Microsoft could limit or close your account. The app asks you to agree to this first.

## Use it

1. Install the Xbox app on your PC and sign in with the account you play on.
2. Download `SatisfactoryXboxSaves.exe` from the [latest release](../../releases/latest) and open it.
3. Press **Read my Xbox cloud**, then pick a tab.

Windows 10 or 11 only. ARM PCs, and Macs running Windows 11 in Parallels, work from version 2.2. The app uses whichever account the Xbox app is signed in to. Press **Change user**
to see how to switch.

## Best way to put an edited save on your Xbox

You don't have to do it this way, but it gives the best chance of it working. The app shows the same steps under
**Step-by-step guide** on the Upload tab.

1. On the Xbox, make a brand new save. Quit the game and wait a minute for it to sync.
2. Press **Refresh** and download that save.
3. Edit it, keeping the file name exactly the same.
4. With the game still closed, upload it. The app picks the cloud save with the same name.
5. On the Xbox, highlight Satisfactory, press Menu, then **Manage game and add-ons**, **Saved data**, and choose
   **Delete from console**. **Not "Delete everywhere"**, which wipes the cloud copies too.
6. Start Satisfactory while online and load the save.

Step 5 clears every Satisfactory save on the console, so make sure everything has synced first.

The file name matters because the game files each cloud save under the MD5 of its name.

## Backups

Before every upload, the old cloud copy is saved in `Documents\Satisfactory Xbox backups`. Press **Restore Backup**
on the Upload tab to undo an upload.

## Android

The Android app is for downloading only. It gets your Satisfactory saves (`.sav`) and single blueprints (`.sbp`) from the Xbox cloud
and puts them on your phone. It is read-only, so it can't upload or change anything. To upload, use the Windows app.
See `android/README.md`.

## Windows says "protected your PC"

The app is not signed with a paid code-signing certificate, so Windows SmartScreen may warn
you. Click **More info**, then **Run anyway** if you trust it. Every release lists a
SHA-256 checksum in `SHA256SUMS.txt`, and the exe is built by GitHub from the source in this
repository. Some antivirus programs also flag any program made this way. The full source is
in this repository.

## Privacy and what it touches

- The app talks only to Xbox and Microsoft's own storage, using the Xbox app's sign-in on your PC. It never sees your password.
- It reads and changes only Satisfactory's saves and blueprints.
- Save files contain your gamertag and account ID. Save readers you upload them to will be able to see them.

## Limits

- It replaces saves that already exist in the cloud. It can't create a new one, so make one in the game first.
- To upload a blueprint, the account needs at least one blueprint made in the game.
- It depends on how the Xbox app works today. A Microsoft update could break it.

## Build it yourself

`pip install pyinstaller`, then `pyinstaller --onefile --windowed --name SatisfactoryXboxSaves --icon assets/satisfactory.ico --add-data "assets/icon-256.png;assets" satisfactory_xbox_saves.py`.
Releases are built automatically by `.github/workflows/build.yml` when a release is published.

## Licence and credits

The Windows app is **GNU GPL v3** (see `LICENSE`). Its Xbox cloud access is derived from
[Save Garage](https://github.com/NotHGM/save-garage) by LotteWS, also GNU GPL v3.
The Android app is separate and stays under the MIT licence in `android/LICENSE`. It uses
[ardax12's xbox-cloud-save-downloader](https://github.com/ardax12/xbox-cloud-save-downloader) (MIT).

The app icon is the Satisfactory logo from [Dashboard Icons](https://dashboardicons.com/icons/satisfactory). Satisfactory and its logo belong to Coffee Stain Studios; this is an unofficial fan tool.

Not affiliated with Coffee Stain Studios, Microsoft, Save Garage or ardax12.
