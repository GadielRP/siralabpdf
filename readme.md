
---

## 📦 Requisitos

- Python 3.9 o superior
- Proyecto en Google Cloud con **Gmail API** habilitada
- Archivo **`credentials.json`** (credenciales OAuth tipo *Desktop app*) en la raíz del proyecto  
  *(No se incluye en el repo; NO lo subas a GitHub)*

---

## 🔐 Configuración de OAuth (resumen rápido)

1. Ve a **Google Cloud Console** → *APIs & Services* → **Credentials**.
2. Crea **OAuth client ID** tipo **Desktop app** y descarga el JSON.
3. Renómbralo a **`credentials.json`** y colócalo en la raíz del proyecto.
4. En *OAuth consent screen*:
   - **User type**: External
   - **Publishing status**: Testing
   - Agrega tu correo en **Test users**.
5. La 1.ª vez que ejecutes, se abrirá el navegador para autorizar y se creará **`token.json`** (no lo subas al repo).

> Si ves *“Acceso bloqueado”* (403): tu cuenta no está agregada como **Test user** o la app no está en **Testing**.

---

## 🔧 Instalación

```bash
# Crear y activar entorno virtual (recomendado)
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
# source .venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt
