"""allauth's password forms, as this site shows them (see ACCOUNT_FORMS and
templates/account/password_fields.html)."""

from allauth.account import forms
from django.contrib.auth.password_validation import (
    MinimumLengthValidator,
    NumericPasswordValidator,
    get_default_password_validators,
)


class PasswordCardForm:
    """No placeholders (allauth's repeat the labels), and the password
    rules for the template's rules box."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.pop("placeholder", None)

    def password_rules(self):
        """The rules in AUTH_PASSWORD_VALIDATORS that static/js/password.js
        can check as you type: each one's text and check ("length" or
        "numeric"). The server checks every rule when the form is sent."""
        rules = []
        for validator in get_default_password_validators():
            if isinstance(validator, MinimumLengthValidator):
                rules.append({"text": validator.get_help_text(), "check": "length", "min_length": validator.min_length})
            elif isinstance(validator, NumericPasswordValidator):
                rules.append({"text": validator.get_help_text(), "check": "numeric"})
        return rules


class ChangePasswordForm(PasswordCardForm, forms.ChangePasswordForm):
    pass


class SetPasswordForm(PasswordCardForm, forms.SetPasswordForm):
    pass


class ResetPasswordKeyForm(PasswordCardForm, forms.ResetPasswordKeyForm):
    pass
