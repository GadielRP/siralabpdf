# -*- coding: utf-8 -*-
"""
Flask UI to run the Gmail downloader + PDF renamer pipeline from the browser.
- Renders a clean HTML page (templates/index.html) with a form.
- On submit, executes the pipeline and streams logs back to the page.
"""
import os
import io
import time
from contextlib import redirect_stdout, redirect_stderr
from flask import Flask, render_template, request

# Import pipeline pieces directly so we don't have to shell out to main.py
from gmail_downloader import (
    download_quarter_unread_pdfs,
    DEFAULT_SENDER,
    DEFAULT_DEST_DIR,
)
from renamer import rename_and_organize_pdfs

app = Flask(__name__)

def run_pipeline(sender: str, dest: str, skip_rename: bool) -> str:
    """
    Execute the pipeline and capture stdout/stderr into a string to show on the web UI.
    """
    start = time.time()
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            print("=== Pipeline started ===")
            print(f"Sender filter: {sender}")
            print(f"Destination:  {dest}")
            print(f"Skip rename?: {'Yes' if skip_rename else 'No'}\n")

            downloaded = download_quarter_unread_pdfs(sender=sender, dest_dir=dest)

            if downloaded > 0 and not skip_rename:
                print("\n--- Running rename & organize step ---")
                rename_and_organize_pdfs(dest)
            elif downloaded == 0:
                print("\nNo PDFs downloaded; rename step skipped.")
            else:
                print("\nRename step skipped by user request (--skip-rename).")

            print("\n=== Pipeline finished successfully ===")
    except Exception as e:
        print("\n[ERROR] Unhandled exception during pipeline execution: {}".format(e))
        print("Tip: Check that credentials.json and token.json exist next to app.py and that Gmail API access is granted.")
    finally:
        elapsed = time.time() - start
        print("\nElapsed time: {:.2f} s".format(elapsed))

    return buf.getvalue()

@app.route("/", methods=["GET"])
def index():
    return render_template(
        "index.html",
        default_sender=DEFAULT_SENDER,
        default_dest=DEFAULT_DEST_DIR
    )

@app.route("/run", methods=["POST"])
def run():
    sender = request.form.get("sender") or DEFAULT_SENDER
    dest = request.form.get("dest") or DEFAULT_DEST_DIR
    skip_rename = True if request.form.get("skip_rename") == "on" else False

    # Ensure destination exists (create it if needed)
    try:
        os.makedirs(dest, exist_ok=True)
    except Exception:
        # If creating the chosen dest fails (e.g., permissions), fall back to current folder
        dest = os.path.abspath("./downloads")
        os.makedirs(dest, exist_ok=True)

    logs = run_pipeline(sender, dest, skip_rename)
    return render_template(
        "index.html",
        default_sender=sender,
        default_dest=dest,
        logs=logs,
        executed=True
    )

if __name__ == "__main__":
    # Run the Flask development server. In production use a proper WSGI server.
    app.run(host="0.0.0.0", port=5000, debug=True)
