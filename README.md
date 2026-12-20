# Satisfactory Xbox Save Exporter

Satisfactory on Xbox keeps its saves in Microsoft's cloud, in a format the Satisfactory
save readers can't open directly. This Windows app fetches your saves, lists them by
name and date, and exports the ones you choose as normal `.sav` files.

You can then upload a `.sav` to tools such as the Satisfactory Calculator interactive map.

## Use it

1. On your Xbox, save in Satisfactory, return to the Home screen and wait a minute so it syncs.
2. Download `SatisfactoryXboxSaves.exe` from the [latest release](../../releases/latest) and open it.
3. Click **Get my saves from Xbox**. The first time, the app fetches the downloader it relies on (see below).
4. In the black window, go to microsoft.com/link, enter the code shown, and sign in with the account you play on. Choose Satisfactory when asked.
5. Pick a save in the list and click **Save as .sav**.

Windows 10 or 11 only.

## Android (experimental)

The `android` folder holds a phone version that does the whole job on the phone. See `android/README.md`.

## Windows says "protected your PC"

The app is not signed with a paid code-signing certificate, so Windows SmartScreen may warn
you. Click **More info**, then **Run anyway** if you trust it. Every release lists a
SHA-256 checksum in `SHA256SUMS.txt`, and the exe is built by GitHub from the source in this
repository. Some antivirus programs also flag any program made this way. The full source is
in `satisfactory_xbox_saves.py`.

## Privacy and what it touches

- The app never uploads your saves anywhere. It reads files on your PC only.
- The Xbox download is done by [ardax12's xbox-cloud-save-downloader](https://github.com/ardax12/xbox-cloud-save-downloader) (MIT licence), which only reads from your own Xbox cloud storage. You sign in on Microsoft's own page. This app fetches that tool from its GitHub release and checks it against the checksum published with it. That check catches a corrupted download, but it can't vouch for the tool itself, so read its page if you want to be sure.
- Your save headers contain your Xbox gamertag and account ID. Save readers you upload to will be able to see them.
- Your Microsoft sign-in token is kept by the downloader on your PC only.
- When you sign in, Microsoft's page may say you are signing in to "Minecraft for Android". That is expected: the downloader uses that public Microsoft app ID to sign in, so Microsoft's page names it. You sign in on Microsoft's own page and your password is never given to this app.

## Limits

- It reads saves. It does not edit them or send them back to your Xbox.
- It only works for Satisfactory saves that sync to Xbox cloud storage.
- Tested against a save from game version 1.2.6. Other versions should work, since it only reads the header.

## Build it yourself

`pip install pyinstaller`, then `pyinstaller --onefile --windowed --name SatisfactoryXboxSaves --icon assets/satisfactory.ico --add-data "assets/icon-256.png;assets" satisfactory_xbox_saves.py`.
Releases are built automatically by `.github/workflows/build.yml` when a release is published.

The app icon is the Satisfactory logo from [Dashboard Icons](https://dashboardicons.com/icons/satisfactory). Satisfactory and its logo belong to Coffee Stain Studios; this is an unofficial fan tool.

Not affiliated with Coffee Stain Studios, Microsoft or ardax12.
