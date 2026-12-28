class ConsoleSender:
    async def send_sms(self, phone: str, text: str) -> None:
        print(f"[SMS local] {phone}: {text}", flush=True)

    async def send_email(self, address: str, subject: str, text: str) -> None:
        print(f"[Correo local] {address}: {subject}. {text}", flush=True)
