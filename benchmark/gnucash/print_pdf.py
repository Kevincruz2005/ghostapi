"""Print HTML reports to PDF through WebKitGTK, the engine GnuCash prints with. No window or dialog opens.

Usage: python3 print_pdf.py HTML_DIR PDF_DIR
"""

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402


def main(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    queue = sorted(source.glob("*.html"))
    window = Gtk.OffscreenWindow()
    view = WebKit2.WebView()
    view.get_settings().set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
    window.add(view)
    window.show_all()
    failures = []

    def load_next() -> bool:
        if queue:
            view.load_uri(queue[0].resolve().as_uri())
        else:
            Gtk.main_quit()
        return False

    def loaded(_view: WebKit2.WebView, event: WebKit2.LoadEvent) -> None:
        if event != WebKit2.LoadEvent.FINISHED:
            return
        settings = Gtk.PrintSettings()
        settings.set_printer("Print to File")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, (target / f"{queue[0].stem}.pdf").resolve().as_uri())
        job = WebKit2.PrintOperation.new(view)
        job.set_print_settings(settings)
        job.connect("failed", lambda _job, error: failures.append(f"{queue[0].name}: {error.message}"))
        job.connect("finished", lambda _job: (queue.pop(0), GLib.idle_add(load_next)))
        job.print_()
        view.current_job = job  # keep a reference until it finishes

    view.connect("load-changed", loaded)
    GLib.idle_add(load_next)
    Gtk.main()
    if failures:
        sys.exit("\n".join(failures))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
