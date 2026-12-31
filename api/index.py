import os
import sys
from pathlib import Path

# Add backend directory to sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_settings_module = os.environ.get('DJANGO_SETTINGS_MODULE', '').strip()
os.environ['DJANGO_SETTINGS_MODULE'] = _settings_module or 'brixellabs_backend.settings'

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()

# Vercel serverless entry point
app = application
