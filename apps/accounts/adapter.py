"""How allauth (sign-up and sign-in) behaves on this site."""

import logging
import smtplib

from allauth.account.adapter import DefaultAccountAdapter
from django.contrib import messages

logger = logging.getLogger(__name__)

SEND_FAILED_MESSAGE = "There was a problem generating your verification email, sorry! Please try again later."


class AccountAdapter(DefaultAccountAdapter):
    def get_login_stages(self):
        # By dotted path: importing allauth's stages here would be circular.
        ours = "apps.accounts.stages.StaffSkipEmailVerificationStage"
        default = "allauth.account.stages.EmailVerificationStage"
        return [ours if stage == default else stage for stage in super().get_login_stages()]

    def send_mail(self, template_prefix, email, context):
        """Send an allauth email; if the mail server fails, log it and carry on.

        Without this, a mail outage or a wrong SMTP password turns sign-up
        and sign-in into a server error. The error goes to the log (the
        journal on the server), and the person sees SEND_FAILED_MESSAGE.
        """
        try:
            super().send_mail(template_prefix, email, context)
        except (smtplib.SMTPException, OSError):
            logger.exception("Could not send the %s email", template_prefix)
            if self.request is not None:
                messages.error(self.request, SEND_FAILED_MESSAGE)
