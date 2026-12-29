import json
import smtplib
from email.message import EmailMessage

import httpx
import pytest
from identity.adapters.external.messaging import (
    ConsoleSender,
    LiveSender,
    SmtpMail,
    WhatsAppCodes,
)
from identity.application.errors import DeliveryFailed
from identity.main import recipients

PHONE = "+51987654321"


def whatsapp(handler: httpx.MockTransport) -> WhatsAppCodes:
    client = httpx.AsyncClient(transport=handler)
    return WhatsAppCodes(client, "token", "123", "codigo_acceso", "es", "v27.0")


async def test_whatsapp_sends_the_template() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    await whatsapp(httpx.MockTransport(answer)).send(PHONE, "482913")
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://graph.facebook.com/v27.0/123/messages"
    assert request.headers["authorization"] == "Bearer token"
    assert body["to"] == "51987654321"
    parts = body["template"]["components"]
    assert [part["parameters"][0]["text"] for part in parts] == ["482913", "482913"]


@pytest.mark.parametrize("content", [b'{"error": {"code": 131030}}', b"no es json", b"[]"])
async def test_whatsapp_rejection_is_reported_without_personal_data(
    content: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(400, content=content))
    with pytest.raises(DeliveryFailed):
        await whatsapp(transport).send(PHONE, "482913")
    record = caplog.records[-1].__dict__
    assert record["status"] == 400
    assert "987654321" not in str(record) and "482913" not in str(record)


async def test_whatsapp_down_is_reported() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("caído")

    with pytest.raises(DeliveryFailed):
        await whatsapp(httpx.MockTransport(fail)).send(PHONE, "482913")


async def test_local_only_reaches_listed_recipients(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent: list[EmailMessage] = []
    monkeypatch.setattr(SmtpMail, "_deliver", lambda _, message: sent.append(message))
    calls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={})

    mail = SmtpMail("smtp.ejemplo.pe", 587, "yo@ejemplo.pe", "clave", "yo@ejemplo.pe")
    listed = recipients("987 654 321, Yo@Ejemplo.pe")
    sender = LiveSender(whatsapp(httpx.MockTransport(answer)), mail, listed, ConsoleSender())
    await sender.send_code(PHONE, "111111")
    await sender.send_code("+51911111111", "222222")
    await sender.send_email("yo@ejemplo.pe", "Hola", "Texto")
    await sender.send_email("otra@ejemplo.pe", "Hola", "Texto")
    output = capsys.readouterr().out
    assert len(calls) == 1
    assert [message["To"] for message in sent] == ["yo@ejemplo.pe"]
    assert "+51911111111" in output and "otra@ejemplo.pe" in output
    assert PHONE not in output


async def test_missing_channel_fails_outside_local() -> None:
    with pytest.raises(DeliveryFailed):
        await LiveSender(None, None).send_code(PHONE, "111111")


async def test_email_failures_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject(_: SmtpMail, message: EmailMessage) -> None:
        raise smtplib.SMTPAuthenticationError(535, b"rechazado")

    monkeypatch.setattr(SmtpMail, "_deliver", reject)
    mail = SmtpMail("smtp.ejemplo.pe", 587, "yo@ejemplo.pe", "clave", "yo@ejemplo.pe")
    with pytest.raises(DeliveryFailed):
        await mail.send("ana@ejemplo.pe", "Hola", "Texto")
    with pytest.raises(DeliveryFailed):
        await mail.send("ana@ejemplo.pe\nBcc: x@ejemplo.pe", "Hola", "Texto")
