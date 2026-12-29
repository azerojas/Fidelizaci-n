import base64

import httpx
from service_kit.messaging import PubSubPublisher


class LocalSecrets:
    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    async def put(self, name: str, value: str) -> None:
        self._values[name] = value

    async def get(self, name: str) -> str | None:
        return self._values.get(name)


class GoogleSecrets:
    BASE_URL = "https://secretmanager.googleapis.com/v1"

    def __init__(self, client: httpx.AsyncClient, project: str) -> None:
        self._client = client
        self._project = project

    async def _headers(self) -> dict[str, str]:
        response = await self._client.get(
            PubSubPublisher.METADATA_URL, headers={"Metadata-Flavor": "Google"}, timeout=5
        )
        response.raise_for_status()
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def put(self, name: str, value: str) -> None:
        headers = await self._headers()
        parent = f"{self.BASE_URL}/projects/{self._project}/secrets"
        created = await self._client.post(
            parent,
            params={"secretId": name},
            json={"replication": {"automatic": {}}},
            headers=headers,
            timeout=5,
        )
        if created.status_code != 409:
            created.raise_for_status()
        added = await self._client.post(
            f"{parent}/{name}:addVersion",
            json={"payload": {"data": base64.b64encode(value.encode()).decode()}},
            headers=headers,
            timeout=5,
        )
        added.raise_for_status()

    async def get(self, name: str) -> str | None:
        response = await self._client.get(
            f"{self.BASE_URL}/projects/{self._project}/secrets/{name}/versions/latest:access",
            headers=await self._headers(),
            timeout=5,
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return base64.b64decode(response.json()["payload"]["data"]).decode()
