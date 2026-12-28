from datetime import datetime
from uuid import UUID

from loyalty.application.errors import RewardNotFound
from loyalty.application.ports.cards import CardReader
from loyalty.application.ports.qr import QrTokens
from loyalty.domain.errors import InsufficientBalance


async def issue_redemption_token(
    reader: CardReader, tokens: QrTokens, customer_id: UUID, reward_id: UUID
) -> tuple[str, datetime]:
    for card in await reader.cards(customer_id):
        for reward in card.rewards:
            if reward.id == reward_id:
                if not reward.available:
                    raise InsufficientBalance
                return tokens.issue_redemption(customer_id, card.tenant_id, reward_id)
    raise RewardNotFound
