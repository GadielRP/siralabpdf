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
from google.auth.exceptions import RefreshError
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
# Auth con auto-recuperación de token
# ────────────────────────────────────────────────────────────────────────────────
def get_gmail_service(credentials_path: str = "credentials.json", token_path: str = "token.json"):
    """
    Devuelve un servicio de Gmail listo para usar. Maneja automáticamente:
      - token expirado o revocado (invalid_grant): borra token.json y re-autoriza.
      - ausencia de refresh_token: fuerza flujo OAuth.
    Siempre imprime mensajes claros con el código de error si algo falla.
    """
    def run_oauth_flow():
        if not os.path.exists(credentials_path):
            raise FileNotFoundError(
                f"[AUTH] No se encontró {credentials_path}. Colócalo junto a main.py."
            )
        flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
        creds_local = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as token:
            token.write(creds_local.to_json())
        print("[AUTH] Autorización completada. Se generó token.json.")
        return creds_local

    # 1) Cargar token previo (si existe)
    creds = None
    if os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        except Exception as e:
            print(f"[AUTH] token.json inválido o corrupto. Se reautorizará. Detalle: {e}")
            try:
                os.remove(token_path)
            except Exception:
                pass
            creds = None

    # 2) Validar/actualizar credenciales
    if not creds or not creds.valid:
        # a) Tenemos refresh_token → intentar refrescar
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                print("[AUTH] Token refrescado correctamente.")
            except RefreshError as e:
                # Caso típico: invalid_grant (revocado/expirado)
                err = getattr(e, "args", [""])[0]
                print(f"[AUTH][ERROR] No se pudo refrescar token (posible 'invalid_grant'). "
                      f"Se borrará token.json y se pedirá autorización de nuevo. Detalle: {err}")
                try:
                    if os.path.exists(token_path):
                        os.remove(token_path)
                except Exception:
                    pass
                creds = run_oauth_flow()
            except Exception as e:
                print(f"[AUTH][ERROR] Falló el refresco del token. Se reautorizará. Detalle: {e}")
                try:
                    if os.path.exists(token_path):
                        os.remove(token_path)
                except Exception:
                    pass
                creds = run_oauth_flow()
        else:
            # b) No hay token/refresh → flujo OAuth completo
            creds = run_oauth_flow()
    # 3) Construir servicio
    try:
        service = build("gmail", "v1", credentials=creds)
    except Exception as e:
        raise RuntimeError(f"[AUTH][ERROR] No se pudo construir el servicio de Gmail. Detalle: {e}")
    return service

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
# API pública
# ────────────────────────────────────────────────────────────────────────────────
def download_quarter_unread_pdfs(sender: str = DEFAULT_SENDER,
                                 dest_dir: str = DEFAULT_DEST_DIR,
                                 max_results: int = MAX_RESULTS) -> int:
    """
    Descarga PDFs adjuntos de correos NO LEÍDOS del remitente indicado,
    dentro del trimestre actual + 7 días hábiles de gracia. Devuelve # de PDFs descargados.
    Maneja errores y muestra códigos/detalles.
    """
    os.makedirs(dest_dir, exist_ok=True)

    try:
        socket.setdefaulttimeout(30)  # evita bloqueos largos de red
    except Exception:
        pass

    # Servicio con auto-recuperación de token
    try:
        service = get_gmail_service()
    except Exception as e:
        print(f"[ERROR][SERVICE] No se pudo inicializar el servicio de Gmail. Detalle: {e}")
        return 0

    user = "me"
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
        code = getattr(e, "status_code", None) or getattr(getattr(e, "resp", None), "status", "HTTP?")
        print(f"[ERROR][LIST] No se pudieron listar los mensajes. HTTP {code}. Detalle: {e}")
        return 0
    except Exception as e:
        print(f"[ERROR][LIST] Error inesperado al listar mensajes: {e}")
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
                    code = getattr(e, "status_code", None) or getattr(getattr(e, "resp", None), "status", "HTTP?")
                    if code in (403, 429, 500, 503) and attempt < 2:
                        wait = (attempt + 1) * 2
                        tqdm.write(f"[WARN][GET {code}] Reintentando {msg_id} en {wait}s…")
                        time.sleep(wait)
                        continue
                    else:
                        tqdm.write(f"[ERROR][GET {code}] No se pudo leer {msg_id}. Detalle: {e}")
                        errors += 1
                        break
                except Exception as e:
                    tqdm.write(f"[ERROR][GET] Excepción inesperada leyendo {msg_id}: {e}")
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
                            # Descarga con reintentos y mensajes claros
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
                                    code = getattr(e, "status_code", None) or getattr(getattr(e, "resp", None), "status", "HTTP?")
                                    if code in (403, 429, 500, 503) and attempt < 2:
                                        wait = (attempt + 1) * 2
                                        tqdm.write(f"[WARN][ATT {code}] Reintentando {fname} en {wait}s…")
                                        time.sleep(wait)
                                        continue
                                    else:
                                        tqdm.write(f"[ERROR][ATT {code}] No se pudo bajar {fname} de {msg_id}. Detalle: {e}")
                                        break
                                except Exception as e:
                                    tqdm.write(f"[ERROR][ATT] Error guardando {fname} de {msg_id}: {e}")
                                    break

                    if mime.startswith("multipart/") and "parts" in part:
                        walk(part["parts"])

            walk(parts)
            pbar.set_postfix(descargados=downloaded, errores=errors)
            pbar.update(1)

    print(f"\nListo ✅  PDFs descargados: {downloaded} | Errores: {errors}")
    return downloaded
