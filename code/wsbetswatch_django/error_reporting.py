"""
Exception report for the error mails, without the settings, as swxtrader's.

Django's report lists every setting below the traceback: database, host
names, the mail account, the Reddit client and the other values of the
environment; only keys and passwords are masked. The mail leaves the
server, so the mail_admins handler of settings_dev.py and settings_prod.py
takes this reporter. The error page of DEBUG keeps the settings.
"""

from django.views.debug import ExceptionReporter


# What the missing settings leave of Django's technical_500.txt: the
# headings with nothing below them
EMPTY_SETTINGS_BLOCKS = (
    "Installed Applications:\n''\nInstalled Middleware:\n''\n",
    "Settings:\nUsing settings module \n",
)


class SafeExceptionReporter(ExceptionReporter):
    """
    Exception reporter whose report carries no setting.

    Keeps the traceback, the exception and the request data, which Django
    filters itself (cookies, sensitive POST fields, keys and passwords).
    """

    def get_traceback_data(self):
        """
        Return Django's report data without the settings.

        Returns:
            The context of the report templates, without its settings entry
        """
        data = super().get_traceback_data()
        data.pop("settings", None)
        return data

    def get_traceback_text(self):
        """
        Return the plain-text report without the headings the settings filled.

        Returns:
            The report text, without the Installed Applications, Installed
            Middleware and Settings blocks
        """
        text = super().get_traceback_text()
        for block in EMPTY_SETTINGS_BLOCKS:
            text = text.replace(block, "")
        return text
