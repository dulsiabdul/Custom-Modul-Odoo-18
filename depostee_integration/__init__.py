from datetime import datetime, timedelta
from . import controllers
from . import models
from . import wizards

import logging
_logger = logging.getLogger(__name__)

def _post_init_check_mail_module(env):
    """Post-install hook to verify mail module is ready"""
    if 'mail.channel' not in env.registry.models:
        _logger.warning("⚠️ 'mail' module not fully loaded. Discuss integration will be limited.")
    else:
        _logger.info("✅ 'mail' module detected. Full chat integration enabled.")