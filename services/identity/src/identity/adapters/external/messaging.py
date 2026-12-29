import asyncio
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from identity.application.errors import DeliveryFailed
from identity.application.ports.tools import MessageSender

logger = logging.getLogger("identity.messaging")

GRAPH = "https://graph.facebook.com"
TIMEOUT = 10


class ConsoleSender:
    async def send_code(self, phone: str, code: str) -> None:
        text = f"Tu código es {code}. Vence en 5 minutos. No lo compartas."
        print(f"[SMS local] {phone}: {text}", flush=True)

    async def send_email(self, address: str, subject: str, text: str) -> None:
        print(f"[Correo local] {address}: {subject}. {text}", flush=True)


def _meta_error(response: httpx.Response) -> object:
    try:
        return response.json()["error"]["code"]
    except ValueError, KeyError, TypeError:
        return None


@dataclass(frozen=True, slots=True)
class WhatsAppCodes:
    client: httpx.AsyncClient
    token: str
    phone_number_id: str
    template: str
    language: str
    version: str

    async def send(self, phone: str, code: str) -> None:
        value = [{"type": "text", "text": code}]
        body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone.removeprefix("+"),
            "type": "template",
            "template": {
                "name": self.template,
                "language": {"code": self.language},
                "components": [
                    {"type": "body", "parameters": value},
                    {"type": "button", "sub_type": "url", "index": "0", "parameters": value},
                ],
            },
        }
        try:
            response = await self.client.post(
                f"{GRAPH}/{self.version}/{self.phone_number_id}/messages",
                json=body,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            logger.error("whatsapp_failed", extra={"error_type": type(exc).__name__})
            raise DeliveryFailed from exc
        if response.is_error:
            logger.error(
                "whatsapp_failed",
                extra={"status": response.status_code, "provider_code": _meta_error(response)},
            )
            raise DeliveryFailed


@dataclass(frozen=True, slots=True)
class SmtpMail:
    host: str
    port: int
    user: str
    password: str
    sender: str

    def _deliver(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=TIMEOUT) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(self.user, self.password)
            server.send_message(message)

    async def send(self, address: str, subject: str, text: str) -> None:
        try:
            message = EmailMessage()
            message["From"], message["To"], message["Subject"] = self.sender, address, subject
            message.set_content(text)
            await asyncio.to_thread(self._deliver, message)
        except (OSError, smtplib.SMTPException, ValueError) as exc:
            code = getattr(exc, "smtp_code", None)
            logger.error(
                "email_failed", extra={"error_type": type(exc).__name__, "provider_code": code}
            )
            raise DeliveryFailed from exc


@dataclass(frozen=True, slots=True)
class LiveSender:
    codes: WhatsAppCodes | None
    mail: SmtpMail | None
    only: frozenset[str] | None = None
    fallback: MessageSender | None = None

    def _console(self, configured: bool, recipient: str) -> MessageSender | None:
        if configured and (self.only is None or recipient in self.only):
            return None
        if self.fallback is None:
            raise DeliveryFailed
        return self.fallback

    async def send_code(self, phone: str, code: str) -> None:
        if console := self._console(self.codes is not None, phone):
            return await console.send_code(phone, code)
        assert self.codes
        await self.codes.send(phone, code)

    async def send_email(self, address: str, subject: str, text: str) -> None:
        if console := self._console(self.mail is not None, address):
            return await console.send_email(address, subject, text)
        assert self.mail
        await self.mail.send(address, subject, text)
