# Deployment

## PythonAnywhere standard Web app

This project is a FastAPI app. FastAPI is ASGI, while PythonAnywhere's
standard Web app configuration expects WSGI. Use `pythonanywhere_wsgi.py`
as the WSGI entrypoint.

1. Pull the latest branch on PythonAnywhere:

```bash
cd ~/kyodai-convex-optimization
# Sync only the reviewed release files; do not overwrite the live site.db.
```

2. Install dependencies in the virtual environment used by the Web app:

```bash
pip install -r requirements.txt
```

3. In the PythonAnywhere WSGI configuration file, use:

```python
import sys

project_home = "/home/YOUR_USERNAME/kyodai-convex-optimization"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

from pythonanywhere_wsgi import application
```

Replace `YOUR_USERNAME` with the PythonAnywhere username.

4. Enable **Force HTTPS** in the Web tab and reload the app. Keep the
   server's existing `site.db`; it stores login accounts and study history.
   The app creates a private session key in the account home directory unless
   a server-side `STUDY_SESSION_SECRET` is configured. Never commit this key.

If migrating from the old public WSGI that stored every visitor's mistakes
under account 1, set `os.environ["STUDY_LEGACY_SHARED_USER"] = "1"` before
importing `application` on the first authenticated deployment. The original
mistakes table is retained, and unassignable rows are not shown to any account.

Run the access and study-record tests with `python -m unittest discover -s tests -v`
in a development environment that has `httpx` installed.

## Local development

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8010
```
