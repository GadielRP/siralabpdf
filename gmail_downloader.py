# -*- coding: utf-8 -*-
import os
import re
import time
import base64
import socket
from typing import Optional, List, Tuple
from datetime import date, timedelta

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.auth.transport.requests import Request
from tqdm import tqdm

# ────────────────────────────────────────────────────────────────────────────────
# CONFIG por defecto (puedes sobreescribir desde main.py)
# ────────────────────────────────────────────────────────────────────────────────
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
DEFAULT_SENDER   = "siralab@conagua.gob.mx"
DEFAULT_DEST_DIR = r"C:\Users\DELL\Downloads\NOBORRAR_to_rename"
MAX_RESULTS = 500
GRACE_BUSINESS_DAYS_END = 7  # gracia SOLO al final del trimestre

# ────────────────────────────────────────────────────────────────────────────────
# Auth
# ────────────────────────────────────────────────────────────────────────────────
def get_gmail_service(credentials_path: str = "credentials.json", token_path: str = "token.json"):
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(credentials_path):
                raise FileNotFoundError(f"No se encontró {credentials_path}. Ponlo en esta carpeta.")
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as token:
            token.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)

# ────────────────────────────────────────────────────────────────────────────────
# Fechas/utilidades
# ────────────────────────────────────────────────────────────────────────────────
def to_gmail_date(d: date) -> str:
    return d.strftime("%Y/%m/%d")

def add_business_days(d: date, days: int) -> date:
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    cur = d
    while remaining > 0:
        cur += timedelta(days=step)
        if cur.weekday() < 5:  # lun-vie
            remaining -= 1
    return cur

def current_quarter_range_with_grace(today: Optional[date] = None,
                                     grace_business_days_end: int = GRACE_BUSINESS_DAYS_END) -> Tuple[date, date]:
    if today is None:
        today = date.today()
    y, m = today.year, today.month
    if   1 <= m <= 3:  q_start, q_end = date(y, 1, 1),  date(y, 3, 31)
    elif 4 <= m <= 6:  q_start, q_end = date(y, 4, 1),  date(y, 6, 30)
    elif 7 <= m <= 9:  q_start, q_end = date(y, 7, 1),  date(y, 9, 30)
    else:              q_start, q_end = date(y,10, 1),  date(y,12, 31)
    end_with_grace = add_business_days(q_end, grace_business_days_end)
    return q_start, end_with_grace  # gracia SOLO al final

def safe_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1F]+', "_", name).strip()

def ensure_unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while True:
        candidate = f"{base} ({i}){ext}"
        if not os.path.exists(candidate):
            return candidate
        i += 1

# ────────────────────────────────────────────────────────────────────────────────
# Query (siempre quarter + unread)
# ────────────────────────────────────────────────────────────────────────────────
def build_quarter_unread_query(sender: str) -> str:
    start, end_inclusive = current_quarter_range_with_grace()
    before_exclusive = end_inclusive + timedelta(days=1)  # Gmail 'before' es exclusivo
    parts = [
        "in:anywhere",
        f"from:{sender}",
        "has:attachment",
        "filename:pdf",
        "is:unread",
        f"after:{to_gmail_date(start)}",
        f"before:{to_gmail_date(before_exclusive)}",
    ]
    return " ".join(parts)

# ────────────────────────────────────────────────────────────────────────────────
# API: función pública para que el main “llame a la acción”
# ────────────────────────────────────────────────────────────────────────────────
def download_quarter_unread_pdfs(sender: str = DEFAULT_SENDER,
                                 dest_dir: str = DEFAULT_DEST_DIR,
                                 max_results: int = MAX_RESULTS) -> int:
    """
    Descarga los PDFs adjuntos de correos NO LEÍDOS del remitente indicado,
    dentro del trimestre actual + 7 días hábiles de gracia. Devuelve el número de PDFs descargados.
    """
    os.makedirs(dest_dir, exist_ok=True)
    service = get_gmail_service()
    user = "me"

    try:
        socket.setdefaulttimeout(30)  # evita bloqueos largos
    except Exception:
        pass

    query = build_quarter_unread_query(sender)
    print(f"Usando query: {query}")

    # 1) Listar mensajes (paginación)
    all_ids: List[str] = []
    try:
        resp = service.users().messages().list(userId=user, q=query, maxResults=min(max_results, 500)).execute()
        all_ids.extend([m["id"] for m in resp.get("messages", [])])
        while "nextPageToken" in resp and len(all_ids) < max_results:
            resp = service.users().messages().list(
                userId=user, q=query, pageToken=resp["nextPageToken"],
                maxResults=min(max_results - len(all_ids), 500),
            ).execute()
            all_ids.extend([m["id"] for m in resp.get("messages", [])])
    except HttpError as e:
        print(f"Error listando mensajes: {e}")
        return 0

    if not all_ids:
        print("No se encontraron correos que coincidan.")
        return 0

    print(f"Encontrados {len(all_ids)} mensajes. Descargando adjuntos PDF a:\n  {dest_dir}\n")

    downloaded = 0
    errors = 0

    with tqdm(total=len(all_ids), unit="msg", desc="Procesando correos", leave=True) as pbar:
        for msg_id in all_ids:
            # Descargar mensaje con reintentos
            msg = None
            for attempt in range(3):
                try:
                    msg = service.users().messages().get(userId=user, id=msg_id, format="full").execute()
                    break
                except HttpError as e:
                    if e.resp.status in (403, 429, 500, 503) and attempt < 2:
                        wait = (attempt + 1) * 2
                        tqdm.write(f"Rate/error {e.resp.status} al leer {msg_id}. Reintentando en {wait}s...")
                        time.sleep(wait)
                        continue
                    else:
                        tqdm.write(f"No se pudo leer mensaje {msg_id}: {e}")
                        errors += 1
                        break
                except Exception as e:
                    tqdm.write(f"Error inesperado leyendo {msg_id}: {e}")
                    errors += 1
                    break

            if not msg:
                pbar.update(1)
                continue

            payload = msg.get("payload", {})
            parts = payload.get("parts", []) or []

            def walk(parts_list):
                nonlocal downloaded
                for part in parts_list:
                    mime = part.get("mimeType", "")
                    fname = part.get("filename")
                    if fname and fname.lower().endswith(".pdf"):
                        att_id = part.get("body", {}).get("attachmentId")
                        if att_id:
                            for attempt in range(3):
                                try:
                                    att = service.users().messages().attachments().get(
                                        userId=user, messageId=msg_id, id=att_id
                                    ).execute()
                                    data_b64 = att.get("data")
                                    if data_b64:
                                        file_bytes = base64.urlsafe_b64decode(data_b64.encode("utf-8"))
                                        final_path = ensure_unique_path(os.path.join(dest_dir, safe_filename(fname)))
                                        with open(final_path, "wb") as f:
                                            f.write(file_bytes)
                                        downloaded += 1
                                    break
                                except HttpError as e:
                                    if e.resp.status in (403, 429, 500, 503) and attempt < 2:
                                        wait = (attempt + 1) * 2
                                        tqdm.write(f"Rate/error {e.resp.status} bajando {fname}. Reintentando en {wait}s...")
                                        time.sleep(wait)
                                        continue
                                    else:
                                        tqdm.write(f"No se pudo descargar adjunto {fname} de {msg_id}: {e}")
                                        break
                                except Exception as e:
                                    tqdm.write(f"Error guardando adjunto {fname} de {msg_id}: {e}")
                                    break

                    if mime.startswith("multipart/") and "parts" in part:
                        walk(part["parts"])

            walk(parts)
            pbar.set_postfix(descargados=downloaded, errores=errors)
            pbar.update(1)

    print(f"\nListo ✅  PDFs descargados: {downloaded} | Errores: {errors}")
    return downloaded
