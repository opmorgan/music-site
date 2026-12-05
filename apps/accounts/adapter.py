"""How allauth (sign-up and sign-in) behaves on this site."""

import logging
import smtplib

from allauth.account.adapter import DefaultAccountAdapter
from django.contrib import messages

logger = logging.getLogger(__name__)

VERIFICATION_FAILED = "There was a problem generating your verification email, sorry! Please try again later."
PASSWORD_RESET_FAILED = "There was a problem generating your password reset email, sorry! Please try again later."

# What to tell the person when an email can't be sent, by allauth template
# (the last part of template_prefix). Emails sent during sign-up and
# password reset get the same message whether or not the address has an
# account, so the message doesn't reveal which addresses are registered.
# Notices such as "your password was changed" get none: what they
# report has already happened.
SEND_FAILED_MESSAGES = {
    "email_confirmation_signup": VERIFICATION_FAILED,
    "email_confirmation": VERIFICATION_FAILED,
    "email_confirm": VERIFICATION_FAILED,
    "account_already_exists": VERIFICATION_FAILED,
    "password_reset_key": PASSWORD_RESET_FAILED,
    "password_reset_code": PASSWORD_RESET_FAILED,
    "unknown_account": PASSWORD_RESET_FAILED,
}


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
        journal on the server), and the person sees a message from SEND_FAILED_MESSAGES.
        """
        try:
            super().send_mail(template_prefix, email, context)
        except (smtplib.SMTPException, OSError):
            logger.exception("Could not send the %s email", template_prefix)
            message = SEND_FAILED_MESSAGES.get(template_prefix.rsplit("/", 1)[-1])
            if message and self.request is not None:
                messages.error(self.request, message)
