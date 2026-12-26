import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger("recallx.mail")


def send_reset(address: str, link: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        if s.environment != "production":
            log.warning("SMTP is not configured. Password reset link for %s: %s", address, link)
        else:
            log.error("Password reset requested but SMTP is not configured")
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = s.smtp_from, address, "Reset your RecallX password"
    message.set_content(f"Use this link within 30 minutes to choose a new password:\n\n{link}\n\n"
                        "If you did not ask for this, ignore this message.")
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as server:
        server.starttls()
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password)
        server.send_message(message)
