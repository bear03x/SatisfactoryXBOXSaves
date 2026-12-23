# Satisfactory Saves for Android

The download-only phone app that goes with the Satisfactory Xbox Save Manager for Windows. It signs in to Xbox, downloads
your Satisfactory cloud saves and blueprints. It saves the save you pick as a `.sav` file in your phone's
**Downloads/Satisfactory** folder, ready to upload to Satisfactory save readers.

It is read-only: it can't upload saves or change anything in your Xbox cloud. To upload, use the Windows app.

## Use it

1. On your Xbox, save in Satisfactory, go back to the Home screen and wait a minute.
2. Open the app and tap **Get my files from Xbox**.
3. The first time, tap **Open microsoft.com/link**, enter the code shown, and sign in with the account you play on. The sign-in is remembered, so next time no code is needed.
4. **Saves:** choose one and tap **Save to Downloads**, then upload that file to a save reader.
5. **Blueprints:** tap **Blueprints**, choose a world and a blueprint, then tap **Save blueprint to Downloads**.
   You get a `.sbp` and a `.sbpcfg` in **Downloads/Satisfactory/Blueprints**. Keep the two together.

**Open saves folder** and **Open blueprints folder** take you to your downloaded files.

## Installing the APK

Download `SatisfactorySaves.apk` from the Releases page on your phone and open it. Android will
ask you to allow installs from your browser or Files app, and Play Protect may show a warning,
because the app is not from the Play Store.

Updating from an older version: if Android says the app was not installed, uninstall the old
version first, then install the new one. You will need to sign in again.

## How it is built

A [BeeWare](https://beeware.org) app (Python). `src/xbox_save_harvest` is
[ardax12's xbox-cloud-save-downloader](https://github.com/ardax12/xbox-cloud-save-downloader)
(MIT licence, see the LICENSE file inside that folder), used as a library. The APK is built by
`.github/workflows/build-android.yml`.

When you sign in, Microsoft's page may say you are signing in to "Minecraft for Android". That is expected: the downloader uses that public Microsoft app ID to sign in, so Microsoft's page names it. You sign in on Microsoft's own page and your password is never given to this app.

The app icon is the Satisfactory logo from [Dashboard Icons](https://dashboardicons.com/icons/satisfactory). Satisfactory and its logo belong to Coffee Stain Studios; this is an unofficial fan tool.

Not affiliated with Coffee Stain Studios, Microsoft or ardax12.
