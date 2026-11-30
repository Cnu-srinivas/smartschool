"""System settings: email/SMS delivery, print header/footer, currencies and file types.

Importing the package (the app and the worker import every module's models) registers the
saved email/SMS settings and upload rules with the shared integrations; see ``hooks.py``.
"""

from app.modules.system_config.hooks import register as _register_hooks

_register_hooks()
