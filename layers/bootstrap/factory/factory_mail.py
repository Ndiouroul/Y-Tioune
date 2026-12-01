import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


class MailFactory:
    """
    Factory for SMTP mail client.
    """

    @staticmethod
    def create_client(config):
        """
        Create SMTP connection.
        """

        if config.use_ssl:
            server = smtplib.SMTP_SSL(config.server, config.port)
        else:
            server = smtplib.SMTP(config.server, config.port)
            server.starttls()

        server.login(config.username, config.password)

        return server

    # =========================================================
    # HELPER SEND EMAIL
    # =========================================================
    @staticmethod
    def send_email(server, config, to, subject, body):

        msg = MIMEMultipart()
        msg["From"] = config.default_sender or config.username
        msg["To"] = to
        msg["Subject"] = subject

        msg.attach(MIMEText(body, "plain"))

        server.sendmail(
            msg["From"],
            to,
            msg.as_string()
        )