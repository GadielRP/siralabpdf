# -*- coding: utf-8 -*-
import argparse
import sys
from gmail_downloader import download_quarter_unread_pdfs, DEFAULT_SENDER, DEFAULT_DEST_DIR
from renamer import rename_and_organize_pdfs

def parse_args():
    p = argparse.ArgumentParser(description="Pipeline: descarga quarter-unread de SIRALAB y renombra/organiza.")
    p.add_argument("--sender", default=DEFAULT_SENDER, help="Remitente a filtrar")
    p.add_argument("--dest", default=DEFAULT_DEST_DIR, help="Carpeta destino de descargas y base para renombrado")
    p.add_argument("--skip-rename", action="store_true", help="Solo descargar (omite el paso de renombrar/organizar)")
    return p.parse_args()

def main():
    args = parse_args()
    try:
        downloaded = download_quarter_unread_pdfs(sender=args.sender, dest_dir=args.dest)
        if downloaded > 0 and not args.skip_rename:
            print("\nEjecutando renombrado y organización…")
            rename_and_organize_pdfs(args.dest)
        else:
            if downloaded == 0:
                print("\nNo se descargaron PDFs; no se ejecuta renombrado.")
            else:
                print("\nRenombrado omitido por --skip-rename.")
    except Exception as e:
        print(f"[FATAL] Ocurrió un error no controlado. Detalle: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
