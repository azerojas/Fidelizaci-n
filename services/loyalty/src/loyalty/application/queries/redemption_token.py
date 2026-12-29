from datetime import datetime
from uuid import UUID

from loyalty.application.errors import RewardNotFound
from loyalty.application.ports.cards import CardReader
from loyalty.application.ports.qr import QrTokens
from loyalty.domain.errors import InsufficientBalance


async def issue_redemption_token(
    reader: CardReader, tokens: QrTokens, customer_id: UUID, reward_id: UUID
) -> tuple[str, datetime]:
    cards = await reader.cards(customer_id)
    owned = ((card, reward) for card in cards for reward in card.rewards)
    found = next((item for item in owned if item[1].id == reward_id), None)
    if found is None:
        raise RewardNotFound
    card, reward = found
    if not reward.available:
        raise InsufficientBalance
    return tokens.issue_redemption(customer_id, card.tenant_id, reward_id)
