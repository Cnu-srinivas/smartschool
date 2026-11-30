"""Wire the saved settings into the shared integrations (called once from ``__init__``).

- ``app.integrations.email`` / ``app.integrations.sms``: loaders of the admin-saved SMTP
  account and SMS gateway (each opens its own short session; results cached 30 s);
- ``app.core.storage``: the File Types rules applied to every upload.
"""

from __future__ import annotations

from app.core.storage import register_upload_rule_provider
from app.integrations.email import set_email_config_loader
from app.integrations.sms import set_sms_config_loader
from app.modules.system_config.messaging import load_saved_email_config, load_saved_sms_config
from app.modules.system_config.upload_rules import upload_rule_provider


def register() -> None:
    set_email_config_loader(load_saved_email_config)
    set_sms_config_loader(load_saved_sms_config)
    register_upload_rule_provider(upload_rule_provider)
