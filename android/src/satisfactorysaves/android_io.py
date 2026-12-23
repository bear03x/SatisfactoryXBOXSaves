"""The few things that need Android itself: saving to Downloads, opening a link, copying text.

Uses Chaquopy's Java bridge, which only exists on a phone. Every function here is only
called from the app, never during tests on a computer.
"""
import toga


def _activity():
    return toga.App.app._impl.native


def save_to_downloads(source_path, display_name, subfolder="Satisfactory"):
    """Copy a file into the phone's Downloads/<subfolder> folder. Returns the name it was given."""
    from java import jarray, jbyte, jclass

    resolver = _activity().getContentResolver()
    values = jclass("android.content.ContentValues")()
    values.put("_display_name", display_name)
    values.put("mime_type", "application/octet-stream")
    values.put("relative_path", "Download/" + subfolder)
    downloads = jclass("android.provider.MediaStore$Downloads").EXTERNAL_CONTENT_URI
    uri = resolver.insert(downloads, values)
    if uri is None:
        raise RuntimeError("Android would not create the file in Downloads.")
    out = resolver.openOutputStream(uri)
    try:
        with open(source_path, "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                out.write(jarray(jbyte)(chunk))
        out.flush()
    finally:
        out.close()
    return display_name


def copy_text(label, text):
    from java import jclass

    context = _activity()
    clipboard = context.getSystemService("clipboard")
    clip = jclass("android.content.ClipData").newPlainText(label, text)
    clipboard.setPrimaryClip(clip)


def open_url(url):
    from java import jclass

    intent_class = jclass("android.content.Intent")
    uri = jclass("android.net.Uri").parse(url)
    _activity().startActivity(intent_class(intent_class.ACTION_VIEW, uri))


def open_downloads_folder(subfolder):
    """Show Downloads/<subfolder> in the phone's files app, or just Downloads if it can't."""
    from java import jclass

    intent_class = jclass("android.content.Intent")
    uri = jclass("android.net.Uri").parse(
        "content://com.android.externalstorage.documents/document/primary%3ADownload%2F"
        + subfolder.replace("/", "%2F"))
    intent = intent_class(intent_class.ACTION_VIEW)
    intent.setDataAndType(uri, "vnd.android.document/directory")
    try:
        _activity().startActivity(intent)
    except Exception:  # no app on this phone opens a single folder
        _activity().startActivity(intent_class("android.intent.action.VIEW_DOWNLOADS"))
