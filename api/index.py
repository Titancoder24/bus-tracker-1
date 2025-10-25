import os

# Configure Django settings for WSGI
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smartbus.settings")

from django.core.wsgi import get_wsgi_application

# Vercel Python Runtime looks for a top-level `app` (WSGI/ASGI application)
app = get_wsgi_application()


